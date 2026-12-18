from copy import deepcopy
from pathlib import Path
from urllib.parse import urlparse
import json
import pytest
from sqlalchemy import select
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from app.observability import telemetry as obs
from app.evaluations.contracts import Report,summarize,CaseResult
from app.evaluations.runner import DATASET,load_dataset,ranking,compare
from app.models.agent import AgentExecution
from app.models.task import BackgroundTask
from test_rag import setup,login,add
from test_reliability import setup as queue_setup,process,get_job
from test_agent import new,start,wait

def payload():
    return {"schema_version":1,"dataset":"golden-v1","dataset_sha256":"a"*64,"mode":"fixture","model":"qwen2.5:1.5b","embedding_model":"nomic-embed-text",
            "embedding_dimension":256,"retrieval_mode":"hybrid","top_k":4,"dense_min_score":.55,"keyword_min_coverage":.35,"reranker":"disabled",
            "generated_at":"2026-12-17T12:00:00Z","cases":[
            {"case_id":"order-001","category":"order","kind":"agent","expected":"answered","actual":"answered","checks":{"outcome":True,"facts":True},"elapsed_ms":10.},
            {"case_id":"rag-001","category":"retrieval","kind":"retrieval","expected":"answered","actual":"insufficient_evidence","checks":{"outcome":False,"source_recall":False},"elapsed_ms":30.,"recall_at_k":0.,"precision_at_k":0.,"reciprocal_rank":0.,"citation_fidelity":0.}]}

def test_dataset_and_exact_metrics():
    d,files,sha=load_dataset(DATASET);assert len(d.cases)==75 and len(files)==6 and len(sha)==64
    assert len({c.category for c in d.cases})==8
    recall,precision,rr=ranking([{"source_name":"x"},{"source_name":"y"},{"source_name":"y"}],["y","z"],4)
    assert (recall,precision,rr)==(.5,.25,.5)
    s=summarize(Report.model_validate(payload()))
    assert (s["total"],s["passed"],s["failed"],s["pass_rate"])==(2,1,1,.5)
    assert (s["p50_ms"],s["p95_ms"],s["recall_at_k"],s["citation_fidelity"])==(10.,30.,0.,0.)

def test_regression_and_invalid_schema():
    a=Report.model_validate(payload());b=deepcopy(payload());b["cases"][0]["checks"]["facts"]=False;b=Report.model_validate(b)
    assert compare(b,a)==["order-001"]
    changed=b.model_copy(update={"mode":"local-model"})
    with pytest.raises(ValueError):compare(changed,a)
    d=payload();d["cases"][0]["checks"]["outcome"]=False
    with pytest.raises(ValueError):Report.model_validate(d)
    d=payload();d["cases"].append(d["cases"][0])
    with pytest.raises(ValueError):Report.model_validate(d)
    d=payload();d["cases"][0]["prompt"]="private"
    with pytest.raises(ValueError):Report.model_validate(d)

def test_import_scope_and_validation(setup):
    _,c,_,_=setup
    admin=login(c);other=login(c,"northstar");auditor=login(c,role="auditor");operator=login(c,role="operator")
    assert c.get("/api/v1/evaluations").status_code==401
    assert c.get("/api/v1/evaluations",headers=operator).status_code==403
    assert c.post("/api/v1/evaluations",headers=auditor,json=payload()).status_code==403
    r=c.post("/api/v1/evaluations",headers=admin,json=payload());assert r.status_code==201,r.text
    id=r.json()["id"];assert r.json()["summary"]["pass_rate"]==.5
    assert c.get("/api/v1/evaluations",headers=auditor).json()["total"]==1
    assert c.get("/api/v1/evaluations",headers=other).json()["total"]==0
    assert c.get("/api/v1/evaluations/"+id,headers=other).status_code==404
    assert c.get("/api/v1/evaluations/"+id,headers=auditor).json()["cases"][1]["checks"]["outcome"] is False
    bad=payload();bad["summary"]={"passed":1000}
    assert c.post("/api/v1/evaluations",headers=admin,json=bad).status_code==422
    assert c.post("/api/v1/evaluations",headers=admin,content=b"x"*300000).status_code==413

@pytest.fixture
def telemetry(monkeypatch):
    exporter=InMemorySpanExporter();t=obs.Telemetry("resolveai-test",processor=SimpleSpanProcessor(exporter))
    monkeypatch.setattr(obs,"_runtime",t)
    yield t,exporter
    t.close()

def test_local_trace_metrics_and_no_content(setup,telemetry):
    app,c,_,_=setup;_,exporter=telemetry;h=login(c)
    add(c,h,b"# Policy\nMeridian refund window 30 calendar days.",name="test.md")
    cid=new(c,h)
    r=c.post(f"/api/v1/conversations/{cid}/executions",headers={**h,"traceparent":"00-"+"1"*32+"-"+"2"*16+"-01"},
        json={"message":"Meridian refund window policy 30 calendar days private-marker"})
    assert r.status_code==202
    id=r.json()["id"];trace=r.headers["X-Trace-ID"];assert trace!="1"*32
    d=wait(c,h,id);assert d["status"]=="completed"
    detail=c.get("/api/v1/console/executions/"+id,headers=h).json()
    assert detail["trace_id"]==trace
    spans=[s for s in exporter.get_finished_spans() if f"{s.context.trace_id:032x}"==trace]
    names={s.name for s in spans}
    assert {"http.request","agent.run","graph.classify","ollama.classify","rag.search","ollama.embed","qdrant.search","mcp.call"}<=names,names
    assert "private-marker" not in repr([(s.name,s.attributes,s.events) for s in spans])
    metrics=c.get("/metrics").text
    assert "resolveai_stage_seconds_bucket" in metrics and 'stage="ollama.classify"' in metrics
    assert 'resolveai_inference_tokens_total{direction="input"} 42.0' in metrics
    assert id not in metrics and "private-marker" not in metrics and "/api/v1/executions/{id}" in metrics

def test_queued_trace_survives_outbox(queue_setup,telemetry):
    app,c,_,_=queue_setup;_,exporter=telemetry;h=login(c);cid=new(c,h)
    response=c.post(f"/api/v1/conversations/{cid}/executions",headers=h,json={"message":"Investigate order AUR-1001"})
    assert response.status_code==202
    id=response.json()["id"];trace=response.headers["X-Trace-ID"]
    t=get_job(app,id)
    assert obs.trace_id(t.traceparent)==trace
    # Executed outside HTTP request context, as a separately claimed task.
    assert process(app,id)=="succeeded"
    spans=[s for s in exporter.get_finished_spans() if f"{s.context.trace_id:032x}"==trace]
    names={s.name for s in spans}
    assert {"http.request","worker.agent","agent.run","ollama.classify"}<=names,names
    root=next(s for s in spans if s.name=="http.request")
    worker=next(s for s in spans if s.name=="worker.agent")
    assert worker.parent.span_id==root.context.span_id
    assert 'resolveai_task_attempts_total{kind="agent",status="succeeded"} 1.0' in c.get("/metrics").text

def test_endpoint_allowlist_and_disabled_metrics(setup,monkeypatch):
    _,c,_,_=setup;monkeypatch.setattr(obs,"_runtime",None)
    assert c.get("/metrics").status_code==404
    for endpoint in ["https://example.com/v1/traces","http://127.0.0.1:4318/other","http://user:pass@localhost/v1/traces","http://8.8.8.8/v1/traces"]:
        with pytest.raises(ValueError):obs.validate_endpoint(endpoint)
    obs.validate_endpoint("http://jaeger:4318/v1/traces")

def test_real_otlp_http_export():
    """Real exporter serializes an OTel protobuf to a loopback collector fixture."""
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    received=[]
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            raw=self.rfile.read(int(self.headers["Content-Length"]));msg=ExportTraceServiceRequest();msg.ParseFromString(raw)
            received.append((self.path,msg));self.send_response(200);self.end_headers()
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Receiver)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    t=obs.Telemetry("resolveai-otlp-test",endpoint=f"http://127.0.0.1:{server.server_port}/v1/traces")
    try:
        with t.tracer.start_as_current_span("safe.synthetic.span"):pass
        assert t.provider.force_flush(timeout_millis=5000)
        assert received and received[0][0]=="/v1/traces"
        assert received[0][1].resource_spans[0].scope_spans[0].spans[0].name=="safe.synthetic.span"
    finally:t.close();server.shutdown();server.server_close();thread.join(2)
