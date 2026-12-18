"""Opt-in, local-only OTel + bounded-cardinality Prometheus instrumentation.

No request headers/body, user IDs, order refs, raw exceptions, prompts or excerpts.
Never configure a global provider or automatically inherit external OTel env exporters.
"""
from contextlib import contextmanager
from functools import wraps
from ipaddress import ip_address, ip_network
from threading import Lock
from time import perf_counter
from urllib.parse import urlparse
import os
import atexit
import re
from opentelemetry import context, trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, start_http_server, CONTENT_TYPE_LATEST
import requests

PROP = TraceContextTextMapPropagator()
PARENT = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
_runtime = None
_lock = Lock()
BUCKETS = (.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10,30,60,120,300)

def validate_endpoint(endpoint):
    if not endpoint:return
    a=urlparse(endpoint)
    host=a.hostname
    local=host in {"localhost","jaeger","otel-collector","host.docker.internal"}
    if not local and host:
        try:
            ip=ip_address(host)
            local=ip.is_loopback or (ip.version==4 and any(ip in ip_network(x) for x in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))
        except ValueError:pass
    if not local or a.scheme!="http" or a.username or a.password or a.query or a.fragment or a.path!="/v1/traces":
        raise ValueError("OTLP_TRACES_ENDPOINT must be a local HTTP /v1/traces endpoint")

class Telemetry:
    def __init__(self,service,endpoint="",processor=None):
        validate_endpoint(endpoint)
        self.registry=CollectorRegistry()
        self.http=Counter("resolveai_http_requests_total","HTTP response headers sent",["method","route","status"],registry=self.registry)
        self.http_time=Histogram("resolveai_http_response_seconds","HTTP time to response headers (not complete SSE)",["method","route"],buckets=BUCKETS,registry=self.registry)
        self.stage=Histogram("resolveai_stage_seconds","Instrumented operation duration",["stage","status"],buckets=BUCKETS,registry=self.registry)
        self.tokens=Counter("resolveai_inference_tokens_total","Ollama chat token counts from successful parsed responses",["direction"],registry=self.registry)
        self.attempts=Counter("resolveai_task_attempts_total","Claimed background attempt outcomes",["kind","status"],registry=self.registry)
        self.provider=TracerProvider(resource=Resource({"service.name":service}),shutdown_on_exit=False,sampler=ALWAYS_ON)
        if processor:self.provider.add_span_processor(processor)
        if endpoint:
            class LocalSession(requests.Session):
                def request(self,*args,**kwargs):
                    kwargs["allow_redirects"]=False
                    return super().request(*args,**kwargs)
            session=LocalSession();session.trust_env=False
            # Do not inherit credentials/proxies or OTEL_EXPORTER_OTLP_* env headers.
            exporter=OTLPSpanExporter(endpoint=endpoint,headers={"Content-Type":"application/x-protobuf"},timeout=3,session=session)
            self.provider.add_span_processor(BatchSpanProcessor(exporter,max_queue_size=1024,max_export_batch_size=128,schedule_delay_millis=1000))
        self.tracer=self.provider.get_tracer("resolveai","0.7.0")
    def close(self):self.provider.shutdown()

def configure(service="resolveai-api"):
    global _runtime
    if os.getenv("OBSERVABILITY_ENABLED","false").lower()!="true":return None
    with _lock:
        if _runtime is None:
            _runtime=Telemetry(service,os.getenv("OTLP_TRACES_ENDPOINT",""))
            atexit.register(_runtime.close)
        return _runtime

def runtime():return _runtime

def capture():
    if not _runtime:return None
    carrier={};PROP.inject(carrier)
    value=carrier.get("traceparent")
    return value if value and PARENT.fullmatch(value) else None

def trace_id(parent):
    return parent.split("-")[1] if parent and PARENT.fullmatch(parent) else None

@contextmanager
def parent_context(parent):
    if not _runtime or not parent or not PARENT.fullmatch(parent):
        yield;return
    token=context.attach(PROP.extract({"traceparent":parent},context=context.Context()))
    try:yield
    finally:context.detach(token)

@contextmanager
def span(name, *, stage=True, root=False):
    """Caller supplies fixed operation names, never user-derived strings."""
    t=_runtime
    if not t:
        yield None;return
    started=perf_counter();status="ok"
    with t.tracer.start_as_current_span(name,context=context.Context() if root else None,record_exception=False,set_status_on_exception=False) as current:
        try:
            yield current
            if current.is_recording() and current.status.status_code==StatusCode.ERROR:status="error"
        except BaseException:
            status="error";current.set_status(Status(StatusCode.ERROR));raise
        finally:
            if stage:t.stage.labels(name,status).observe(perf_counter()-started)

def instrument(name):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            with span(name):return fn(*args,**kwargs)
        return wrapped
    return decorate

def record_tokens(input_tokens,output_tokens):
    if _runtime:
        _runtime.tokens.labels("input").inc(input_tokens)
        _runtime.tokens.labels("output").inc(output_tokens)

def record_http(method,route,status,elapsed):
    if not _runtime:return
    # Method is finite; routes come from FastAPI matched templates only.
    method=method if method in {"GET","POST","PATCH","DELETE","PUT","HEAD","OPTIONS"} else "OTHER"
    _runtime.http.labels(method,route,str(status)).inc()
    _runtime.http_time.labels(method,route).observe(elapsed)

def metrics():
    return (generate_latest(_runtime.registry),CONTENT_TYPE_LATEST) if _runtime else None

def start_worker_metrics():
    t=configure("resolveai-worker")
    if t:start_http_server(9101,addr="0.0.0.0",registry=t.registry)
