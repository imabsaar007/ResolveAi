"""Transactional outbox, duplicate-safe claim, bounded retry, lease recovery."""
import logging,random
from app.observability import telemetry as obs
from datetime import timedelta
from uuid import uuid4
from threading import Event,Thread
from sqlalchemy import select,update,func,or_,and_,case
from app.models.task import BackgroundTask
from app.models.entities import now,Organization
from app.workers.lease import Claim,LeaseLost,TaskCancelled,Retryable,current_claim,fence
log=logging.getLogger("resolveai.tasks")
READY=("queued","retry_wait")
TERMINAL=("succeeded","dead","cancelled")

def iso(d):return d.isoformat()+"Z" if d else None
def task_dict(t):
    return {"id":t.id,"kind":t.kind,"resource_id":t.resource_id,"status":t.status,"attempts":t.attempts,"max_attempts":t.max_attempts,"publishes":t.publishes,"publish_failures":t.publish_failures,"due_at":iso(t.due_at),"lease_until":iso(t.lease_until),"created_at":iso(t.created_at),"updated_at":iso(t.updated_at),"finished_at":iso(t.finished_at),"cancel_requested":t.cancel_requested,"error_code":t.error_code,"dead_letter_published":t.dead_letter_published}

class TaskStore:
    def __init__(self,factory,settings):
        self.factory,self.settings=factory,settings
    def enqueue(self,db,kind,tenant,actor,resource):
        # Called within existing business submission transaction.
        # Serialize tenant admission in PostgreSQL; SQLite serializes writer transactions.
        db.execute(update(Organization).where(Organization.id==tenant).values(name=Organization.name))
        pending=db.scalar(select(func.count()).select_from(BackgroundTask).where(BackgroundTask.tenant_id==tenant,BackgroundTask.status.not_in(TERMINAL)))
        if pending>=self.settings.task_pending_limit:
            from fastapi import HTTPException
            raise HTTPException(429,"Workspace background queue is full")
        t=BackgroundTask(kind=kind,tenant_id=tenant,actor_id=actor,resource_id=resource,max_attempts=self.settings.task_max_attempts,traceparent=obs.capture())
        db.add(t);db.flush();return t
    def claim(self,id,kind):
        ts=now()
        with self.factory() as db:
            t=db.scalar(select(BackgroundTask).where(BackgroundTask.id==id,BackgroundTask.kind==kind))
            if not t:return None
            ready=t.status in READY and t.due_at<=ts
            expired=t.status=="running" and t.lease_until<=ts
            if not (ready or expired):return None
            exhausted=t.attempts>=t.max_attempts
            token=str(uuid4());n=t.attempts if exhausted else t.attempts+1
            changed=db.execute(update(BackgroundTask).where(BackgroundTask.id==id,BackgroundTask.kind==kind,BackgroundTask.status==t.status,BackgroundTask.attempts==t.attempts,BackgroundTask.lease_token==t.lease_token,or_(and_(BackgroundTask.status.in_(READY),BackgroundTask.due_at<=ts),and_(BackgroundTask.status=="running",BackgroundTask.lease_until<=ts))).values(status="running",attempts=n,lease_token=token,lease_until=ts+timedelta(seconds=self.settings.task_lease_seconds),updated_at=ts))
            if changed.rowcount!=1:db.rollback();return None
            claim=Claim(id,token,kind,t.resource_id,t.tenant_id,t.actor_id,n,t.max_attempts,exhausted,t.traceparent)
            db.commit();return claim
    def renew(self,c):
        ts=now()
        with self.factory() as db:
            result=db.execute(update(BackgroundTask).where(BackgroundTask.id==c.id,BackgroundTask.status=="running",BackgroundTask.lease_token==c.token,BackgroundTask.lease_until>ts).values(lease_until=ts+timedelta(seconds=self.settings.task_lease_seconds)))
            db.commit();return result.rowcount==1
    def settle(self,db,c,status,error=None,delay=0):
        fence(db,c.resource_id,allow_cancel=True)
        ts=now();due=ts+timedelta(seconds=delay)
        db.execute(update(BackgroundTask).where(BackgroundTask.id==c.id,BackgroundTask.lease_token==c.token).values(status=status,lease_token=None,lease_until=None,error_code=error,due_at=due,publish_after=due,updated_at=ts,finished_at=ts if status in TERMINAL else None))
    def delay(self,attempt):
        bound=min(self.settings.task_retry_max,self.settings.task_retry_base*(2**max(0,attempt-1)))
        return bound+random.uniform(0,min(bound*.25,self.settings.task_retry_max-bound))
    def dispatch(self,publisher,limit=40):
        """Reserve publish window before contacting broker. Lost confirms or API exit
        may duplicate messages after cooldown; claim CAS is authoritative."""
        ts=now()
        eligible=or_(and_(BackgroundTask.status.in_(READY),BackgroundTask.due_at<=ts),and_(BackgroundTask.status=="running",BackgroundTask.lease_until<=ts),and_(BackgroundTask.status=="dead",BackgroundTask.dead_letter_published.is_(False)))
        with self.factory() as db:
            rows=db.execute(select(BackgroundTask.id,BackgroundTask.kind,BackgroundTask.status).where(eligible,BackgroundTask.publish_after<=ts).order_by(BackgroundTask.publish_after,BackgroundTask.id).limit(limit)).all()
        sent=0
        for id,kind,status in rows:
            with self.factory() as db:
                result=db.execute(update(BackgroundTask).where(BackgroundTask.id==id,eligible,BackgroundTask.publish_after<=ts).values(publish_after=ts+timedelta(seconds=self.settings.task_dispatch_seconds),publishes=BackgroundTask.publishes+1,updated_at=ts))
                db.commit()
                if result.rowcount!=1:continue
            try:
                if status=="dead":
                    publisher.dead(id,kind)
                    with self.factory() as db:
                        db.execute(update(BackgroundTask).where(BackgroundTask.id==id,BackgroundTask.status=="dead").values(dead_letter_published=True));db.commit()
                else:publisher.send(id,kind)
                sent+=1
            except Exception as exc:
                log.warning("task publish failed id=%s type=%s",id,type(exc).__name__)
                with self.factory() as db:
                    db.execute(update(BackgroundTask).where(BackgroundTask.id==id).values(publish_failures=BackgroundTask.publish_failures+1));db.commit()
                break  # Avoid stalling an entire dispatch pass when the broker is offline.
        return sent
    def request_cancel(self,db,t):
        result=db.execute(update(BackgroundTask).where(BackgroundTask.id==t.id,BackgroundTask.status.not_in(TERMINAL)).values(cancel_requested=True,updated_at=now(),due_at=case((BackgroundTask.status.in_(READY),now()),else_=BackgroundTask.due_at),publish_after=case((BackgroundTask.status.in_(READY),now()),else_=BackgroundTask.publish_after)))
        db.commit();return result.rowcount==1

class Dispatcher:
    def __init__(self,store,publisher,maintenance=None):
        self.store,self.publisher,self.maintenance=store,publisher,maintenance
        self.stop_event=Event();self.thread=None
    def start(self):
        def loop():
            cycles=0
            while not self.stop_event.is_set():
                try:
                    self.store.dispatch(self.publisher)
                    if cycles%15==0 and self.maintenance:self.maintenance()
                    cycles+=1
                except Exception as exc:log.warning("dispatcher cycle failed type=%s",type(exc).__name__)
                self.stop_event.wait(2)
        self.thread=Thread(target=loop,daemon=True,name="resolveai-outbox");self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=10)
