"""Celery transports opaque SQL task IDs via durable RabbitMQ queues."""
from celery import Celery
from celery.signals import worker_process_init
from app.observability.telemetry import start_worker_metrics

@worker_process_init.connect(weak=False)
def initialize_worker_metrics(**kwargs):
    start_worker_metrics()
from kombu import Queue,Exchange
from app.core.config import Settings

QUEUES={kind:"resolveai."+kind for kind in ("agent","ingestion","maintenance","dead")}
def make_celery(settings,executor=None,broker_override=None):
    broker=broker_override or settings.broker_url
    app=Celery("resolveai",broker=broker,set_as_current=False)
    exchange=Exchange("resolveai",type="direct",durable=True)
    q=[Queue(name,exchange,routing_key=name,durable=True,queue_arguments={"x-dead-letter-exchange":"resolveai","x-dead-letter-routing-key":QUEUES["dead"]} if kind!="dead" else {}) for kind,name in QUEUES.items()]
    app.conf.update(task_queues=q,task_default_queue=QUEUES["agent"],task_default_exchange="resolveai",task_default_routing_key=QUEUES["agent"],task_create_missing_queues=False,
        task_serializer="json",accept_content=["json"],task_ignore_result=True,task_acks_late=True,task_reject_on_worker_lost=True,worker_prefetch_multiplier=1,
        task_publish_retry=False,broker_connection_retry_on_startup=True,broker_connection_timeout=3,broker_transport_options={"confirm_publish":True,"connect_timeout":3},
        task_soft_time_limit=540,task_time_limit=570,worker_cancel_long_running_tasks_on_connection_loss=True,
        beat_schedule={"outbox-recovery":{"task":"resolveai.maintenance","schedule":15.0,"options":{"queue":QUEUES["maintenance"],"expires":30}}})
    def runtime():
        if executor is not None:return executor
        from app.workers.worker_runtime import get_executor
        return get_executor(settings)
    @app.task(name="resolveai.execute_agent",shared=False,lazy=False)
    def execute_agent(id):return runtime().process(id,"agent")
    @app.task(name="resolveai.execute_ingestion",shared=False,lazy=False)
    def execute_ingestion(id):return runtime().process(id,"ingestion")
    @app.task(name="resolveai.maintenance",shared=False,lazy=False)
    def maintenance():
        e=runtime();e.runner.approvals.expire_due()
        return e.store.dispatch(CeleryPublisher(app))
    return app

class CeleryPublisher:
    def __init__(self,app):self.app=app
    def send(self,id,kind):
        self.app.send_task("resolveai.execute_"+kind,args=[id],queue=QUEUES[kind],routing_key=QUEUES[kind],retry=False,delivery_mode=2,timeout=5,confirm_timeout=5,declare=[self.app.amqp.queues[QUEUES[kind]],self.app.amqp.queues[QUEUES["dead"]]])
    def dead(self,id,kind):
        self.app.send_task("resolveai.dead_letter",args=[id,kind],queue=QUEUES["dead"],routing_key=QUEUES["dead"],retry=False,delivery_mode=2,timeout=5,confirm_timeout=5)

celery=make_celery(Settings.load())
