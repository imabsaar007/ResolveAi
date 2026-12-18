"""At-least-once delivery; SQL leases fence stale workers and reconcile committed work."""
import logging
from app.observability import telemetry as obs
from threading import Event,Thread
from sqlalchemy import select
from app.models.agent import AgentExecution
from app.models.knowledge import IngestionJob,DocumentVersion
from app.models.task import BackgroundTask
from app.workers.lease import current_claim,fence,LeaseLost,TaskCancelled,Retryable
log=logging.getLogger("resolveai.executor")

class TaskExecutor:
    def __init__(self,store,runner,knowledge):
        self.store,self.runner,self.knowledge=store,runner,knowledge
    def resource(self,db,c):
        r=db.get(AgentExecution if c.kind=="agent" else IngestionJob,c.resource_id)
        if not r or r.tenant_id!=c.tenant_id or (r.user_id if c.kind=="agent" else r.actor_id)!=c.actor_id:return None
        return r
    def reconcile(self,db,c):
        r=self.resource(db,c)
        if not r:return ("dead","resource_missing")
        if c.kind=="agent":
            if r.status=="completed" or r.outcome=="awaiting_approval":return ("succeeded",None)
            if r.status=="cancelled":return ("cancelled","cancelled")
        else:
            if r.status=="succeeded":return ("succeeded",None)
        if r.status=="failed":
            return ("cancelled" if r.error_code=="cancelled" else "dead",r.error_code or "failed")
        return None
    def finish_if_committed(self,c):
        with self.store.factory() as db:
            fence(db,c.resource_id,allow_cancel=True)
            result=self.reconcile(db,c)
            if result:
                self.store.settle(db,c,*result);db.commit()
                return result[0]
        return None
    def terminal(self,c,code,message,cancel=False):
        done=self.finish_if_committed(c)
        if done:return done
        if c.kind=="agent":self.runner.terminal(c.resource_id,"cancelled" if cancel else "failed",message,code)
        else:self.knowledge.fail(c.resource_id,code,message)
        return self.finish_if_committed(c)
    def retry(self,c,code,message):
        done=self.finish_if_committed(c)
        if done:return done
        cancelled=False
        with self.store.factory() as db:
            fence(db,c.resource_id,allow_cancel=True)
            t=db.get(BackgroundTask,c.id);r=self.resource(db,c)
            cancelled=t.cancel_requested or (c.kind=="agent" and r.cancel_requested)
            if not cancelled and c.attempt<c.max_attempts:
                delay=self.store.delay(c.attempt)
                r.status="queued";r.error_code=code
                if c.kind=="agent":
                    self.runner._append_db(db,r,"queue","retry",{"attempt":c.attempt,"next_attempt":c.attempt+1,"delay_seconds":round(delay,2),"error_code":code})
                else:
                    r.stage="retry_wait";r.progress=0;r.error_message=message[:240]
                    v=db.get(DocumentVersion,r.version_id)
                    if v:v.status="queued"
                self.store.settle(db,c,"retry_wait",code,delay);db.commit()
                return "retry_wait"
        if cancelled:return self.terminal(c,"cancelled","Background job cancelled.",True)
        return self.terminal(c,code,message)
    def process(self,id,kind):
        c=self.store.claim(id,kind)
        if not c:return "ignored"
        with obs.parent_context(c.traceparent),obs.span("worker."+c.kind) as span:
            result=self._process_claim(c)
            if span:
                span.set_attribute("task.attempt",c.attempt)
                span.set_attribute("task.outcome",result)
            t=obs.runtime()
            if t:t.attempts.labels(c.kind,result).inc()
            return result
    def _process_claim(self,c):
        id=c.id
        token=current_claim.set(c);stop=Event()
        def renew():
            while not stop.wait(self.store.settings.task_lease_seconds/3):
                try:
                    if not self.store.renew(c):return
                except Exception:log.warning("lease renewal failed task=%s",c.id)
        heartbeat=Thread(target=renew,daemon=True);heartbeat.start()
        try:
            done=self.finish_if_committed(c)
            if done:return done
            with self.store.factory() as db:
                fence(db,c.resource_id)
                r=self.resource(db,c)
                if c.kind=="agent" and r.cancel_requested:raise TaskCancelled()
                if c.attempt>1 and c.kind=="agent":
                    self.runner._append_db(db,r,"queue","retry_started",{"attempt":c.attempt})
                    db.commit()
            if c.exhausted:return self.terminal(c,"attempts_exhausted","Recovery attempts exhausted. Start a new authorized request.")
            try:
                if c.kind=="agent":self.runner.run(c.resource_id)
                else:self.knowledge.run(c.resource_id)
                done=self.finish_if_committed(c)
                if done:return done
                return self.retry(c,"unfinished","Background operation did not finish.")
            except Retryable as exc:return self.retry(c,exc.code,exc.safe_message)
            except (LeaseLost,TaskCancelled):raise
            except Exception as exc:
                log.warning("worker task failed id=%s type=%s",c.id,type(exc).__name__)
                return self.retry(c,"worker_error","Background operation failed after bounded recovery attempts.")
        except TaskCancelled:
            try:return self.terminal(c,"cancelled","Background job cancelled. No new business action was executed.",True)
            except LeaseLost:return "lease_lost"
        except LeaseLost:return "lease_lost"
        except Exception as exc:
            # A DB/connectivity failure here leaves the lease to expire; dispatcher recovers it.
            log.warning("task settlement deferred id=%s type=%s",id,type(exc).__name__)
            return "deferred"
        finally:
            stop.set();heartbeat.join(timeout=1);current_claim.reset(token)
