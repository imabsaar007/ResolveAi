"""Single-process bounded execution runner, with durable operational checkpoints."""
import logging
from contextvars import copy_context
from app.observability import telemetry as obs
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import monotonic
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.workers.lease import fence,current_claim,LeaseLost,TaskCancelled,Retryable
from app.agents.resilient_provider import ResilientProvider
from fastapi import HTTPException
from app.models.entities import User, now
from app.models.task import BackgroundTask
from app.models.agent import Conversation, AgentExecution, Message, AgentCheckpoint, ToolInvocation
from app.agents.provider import OllamaProvider, ProviderFailure
from app.agents.graph import build_graph, GraphFailure
from app.agents.tools import execute_tool
from app.services.operations import audit
from app.rag.contracts import SearchRequest,RAGFailure
from app.mcp_tools.server import Actor

log=logging.getLogger("resolveai.agent")
TERMINAL={"completed","failed","cancelled"}

class Cancelled(Exception): pass

def event_dict(row):
    return {"sequence":row.sequence,"node":row.node,"event_type":row.event_type,"payload":row.payload,"created_at":row.created_at.isoformat()+"Z"}

def run_dict(run):
    return {"id":run.id,"conversation_id":run.conversation_id,"status":"awaiting_approval" if run.status=="running" and run.outcome=="awaiting_approval" else run.status,"cancel_requested":run.cancel_requested,
            "intent":run.intent,"model":run.model,"order_reference":run.order_reference,"outcome":run.outcome,
            "result":run.result,"error_code":run.error_code,"input_tokens":run.input_tokens,"output_tokens":run.output_tokens,
            "duration_ms":run.duration_ms,"created_at":run.created_at.isoformat()+"Z",
            "finished_at":run.finished_at.isoformat()+"Z" if run.finished_at else None}

def owner_run(db,user_id,tenant_id,run_id):
    run=db.scalar(select(AgentExecution).where(AgentExecution.id==run_id,AgentExecution.user_id==user_id,AgentExecution.tenant_id==tenant_id))
    if not run: raise HTTPException(404,"Execution not found")
    return run

def owner_conversation(db,user_id,tenant_id,conversation_id):
    c=db.scalar(select(Conversation).where(Conversation.id==conversation_id,Conversation.user_id==user_id,Conversation.tenant_id==tenant_id))
    if not c: raise HTTPException(404,"Conversation not found")
    return c

class AgentRunner:
    def __init__(self,factory,settings,provider=None,knowledge=None,gateway=None,approvals=None,task_store=None):
        self.factory,self.settings=factory,settings
        self.knowledge=knowledge
        self.gateway=gateway;self.approvals=approvals;self.task_store=task_store
        self.provider=provider or ResilientProvider(settings)
        self.pool=None
        self.slots=None
    def start(self):
        if self.task_store:
            if self.approvals:self.approvals.expire_due()
            return
        # Phase 2 is single API process; no distributed worker ownership yet.
        # A crashed process must not leave an execution permanently active.
        with self.factory() as db:
            stale=db.scalars(select(AgentExecution.id).where(AgentExecution.status.in_(["queued","running"]),AgentExecution.outcome.is_distinct_from("awaiting_approval"))).all()
        for id_ in stale:
            self.terminal(id_,"failed","Execution was interrupted by an API restart. Start a new investigation.","interrupted")
        if self.approvals:self.approvals.expire_due()
        self.pool=ThreadPoolExecutor(max_workers=self.settings.agent_concurrency,thread_name_prefix="resolveai-agent")
        self.slots=BoundedSemaphore(self.settings.agent_concurrency)
    def stop(self):
        if self.pool:
            self.pool.shutdown(wait=True,cancel_futures=False)
            self.pool=None
    def _append_db(self,db,run,node,event_type,payload,snapshot=None):
        seq=(db.scalar(select(func.max(AgentCheckpoint.sequence)).where(AgentCheckpoint.execution_id==run.id)) or 0)+1
        db.add(AgentCheckpoint(tenant_id=run.tenant_id,execution_id=run.id,sequence=seq,node=node,event_type=event_type,payload=payload,snapshot=snapshot))
    def emit(self,run_id,node,event_type,payload,snapshot=None):
        with self.factory() as db:
            fence(db,run_id)
            run=db.get(AgentExecution,run_id)
            if not run or run.status in TERMINAL: raise Cancelled()
            if snapshot:
                if snapshot.get("model"):run.model=snapshot["model"]
                run.intent=snapshot.get("intent")
                run.order_reference=snapshot.get("reference")
                run.input_tokens=snapshot.get("input_tokens",0)
                run.output_tokens=snapshot.get("output_tokens",0)
            self._append_db(db,run,node,event_type,payload,snapshot)
            db.commit()
    def submit(self,db,user,conversation,message,correlation_id):
        if not self.task_store and (not self.pool or not self.slots): raise HTTPException(503,"Agent runner unavailable")
        if not self.task_store and not self.slots.acquire(blocking=False):
            raise HTTPException(429,"Local model is busy. Wait for the current investigation to finish.")
        run_id=None
        try:
            # Active-marker unique constraint prevents simultaneous runs in one conversation.
            run=AgentExecution(tenant_id=user.tenant_id,user_id=user.id,conversation_id=conversation.id,correlation_id=correlation_id,model=self.settings.ollama_model,traceparent=obs.capture())
            db.add(run);db.flush();run_id=run.id
            db.add(Message(tenant_id=user.tenant_id,execution_id=run.id,role="user",content=message))
            conversation.updated_at=now()
            # Keep default title generic rather than copying potentially sensitive user content.
            self._append_db(db,run,"queue","queued",{"status":"queued"})
            audit(db,user,"agent.started",run.id,correlation_id)
            if self.task_store:self.task_store.enqueue(db,"agent",user.tenant_id,user.id,run_id)
            db.commit()
            result=run_dict(run)
            if not self.task_store:self.pool.submit(copy_context().run,self.run,run_id)
            return result
        except IntegrityError:
            db.rollback()
            if self.slots:self.slots.release()
            raise HTTPException(409,"A conversation can have only one active investigation.") from None
        except Exception:
            db.rollback()
            if self.slots:self.slots.release()
            if run_id and not self.task_store:
                self.terminal(run_id,"failed","Could not start the investigation.","runner_unavailable")
            raise
    def check(self,run_id,deadline):
        if monotonic()>deadline: raise GraphFailure("execution_timeout","Investigation exceeded its time budget.")
        with self.factory() as db:
            fence(db,run_id)
            run=db.get(AgentExecution,run_id)
            if not run or run.cancel_requested or run.status in TERMINAL:
                raise Cancelled()
    def call(self,run_id,name,args,index,tenant_id,user_id):
        start=monotonic()
        try:
            result=self.gateway.call(Actor(tenant_id,user_id,"agent",run_id),name,args)
            status="ok" if result.get("found") else "not_found"
        except HTTPException as exc:
            result={"error":"tool_unavailable" if exc.status_code==503 else "tool_failed","message":str(exc.detail)};status="error"
        except RAGFailure as exc:
            result={"error":exc.code,"message":exc.safe_message};status="error"
        except (LeaseLost,TaskCancelled,Retryable):raise
        except Exception:
            result={"error":"tool_failed"};status="error"
        duration=int((monotonic()-start)*1000)
        with self.factory() as db:
            fence(db,run_id)
            run=db.get(AgentExecution,run_id)
            if not run or run.status in TERMINAL: raise Cancelled()
            record=ToolInvocation(tenant_id=tenant_id,execution_id=run_id,sequence=(db.scalar(select(func.max(ToolInvocation.sequence)).where(ToolInvocation.execution_id==run_id)) or 0)+1,name=name,arguments=args,result=result,status=status,duration_ms=duration)
            db.add(record)
            self._append_db(db,run,"execute_tools","tool",{"name":name,"arguments":args,"status":status,"result":result,"duration_ms":duration})
            db.commit()
        if status=="error":
            raise GraphFailure(result.get("error","tool_failed"),result.get("message","An authorized investigation tool failed."))
        return result
    def terminal(self,run_id,status,message,error_code=None,state=None,duration_ms=None):
        with self.factory() as db:
            fence(db,run_id,allow_cancel=True)
            run=db.get(AgentExecution,run_id)
            if not run or run.status in TERMINAL or run.outcome=="awaiting_approval": return
            claim=current_claim.get()
            task_cancel=bool(claim and db.scalar(select(BackgroundTask.cancel_requested).where(BackgroundTask.id==claim.id)))
            if status=="completed" and (run.cancel_requested or task_cancel):
                status,message,error_code,state="cancelled","Investigation cancelled. No business state was changed.","cancelled",None
            run.status=status;run.active_marker=None;run.finished_at=now()
            run.error_code=error_code;run.result=message;run.duration_ms=duration_ms
            if state:
                if state.get("model"):run.model=state["model"]
                run.intent=state.get("intent")
                run.order_reference=state.get("reference")
                run.outcome=state.get("outcome")
                run.input_tokens=state.get("input_tokens",0);run.output_tokens=state.get("output_tokens",0)
            c=db.get(Conversation,run.conversation_id)
            if c:
                c.updated_at=now()
                if state and state.get("outcome")=="answered" and status=="completed":
                    c.last_reference=state.get("reference")
            db.add(Message(tenant_id=run.tenant_id,execution_id=run.id,role="assistant",content=message))
            user=db.get(User,run.user_id)
            if user: audit(db,user,"agent."+status,run.id,run.correlation_id)
            self._append_db(db,run,"terminal","done",{"status":status,"outcome":run.outcome,"error_code":error_code,"result":message,"duration_ms":duration_ms,"input_tokens":run.input_tokens,"output_tokens":run.output_tokens})
            db.commit()
    @obs.instrument("agent.run")
    def run(self,run_id):
        began=monotonic();deadline=began+self.settings.agent_timeout_seconds
        duration=lambda:int((monotonic()-began)*1000)
        try:
            with self.factory() as db:
                fence(db,run_id)
                run=db.get(AgentExecution,run_id)
                if not run or run.status in TERMINAL or run.outcome=="awaiting_approval":return
                if run.cancel_requested: raise Cancelled()
                run.status="running";run.started_at=now();run.error_code=None;run.model=self.settings.ollama_model
                c=db.get(Conversation,run.conversation_id)
                message=db.scalar(select(Message.content).where(Message.execution_id==run_id,Message.role=="user"))
                initial={"execution_id":run.id,"tenant_id":run.tenant_id,"user_id":run.user_id,"conversation_id":run.conversation_id,"message":message,"previous_reference":c.last_reference,"tools":[],"tool_results":[],"input_tokens":0,"output_tokens":0,"model":self.settings.ollama_model}
                self._append_db(db,run,"start","running",{"status":"running","engine":"langgraph"})
                db.commit()
            graph=build_graph(self.provider,lambda:self.check(run_id,deadline),lambda n,e,p,s:self.emit(run_id,n,e,p,s),
                              lambda n,a,i:self.call(run_id,n,a,i,initial["tenant_id"],initial["user_id"]))
            result=graph.invoke(initial,config={"recursion_limit":12})
            self.check(run_id,deadline)
            if result.get("outcome")=="refund_proposal":
                proposal=self.gateway.call(Actor(initial["tenant_id"],initial["user_id"],"agent",run_id),"propose_refund",{"reference":result["reference"]})
                if proposal.get("found"):return  # SQL pause already committed; release the runner slot.
                result["outcome"]="refund_not_proposed"
                result["response"]="Refund request was not created. "+proposal.get("reason","Not authorized or no longer eligible.")+" No payment was changed."
            # Stream only validated, grounded final response chunks. Not raw LLM tokens.
            response=result["response"]
            for pos in range(0,len(response),90):
                self.check(run_id,deadline)
                self.emit(run_id,"render_response","delta",{"text":response[pos:pos+90]})
            self.check(run_id,deadline)
            self.terminal(run_id,"completed",response,state=result,duration_ms=duration())
        except Cancelled:
            self.terminal(run_id,"cancelled","Investigation cancelled. No business state was changed.","cancelled",duration_ms=duration())
        except (LeaseLost,TaskCancelled,Retryable):raise
        except (ProviderFailure,GraphFailure) as exc:
            if current_claim.get() and exc.code in {"model_timeout","model_unavailable","model_circuit_open","execution_timeout","tool_unavailable","embedding_unavailable","vector_unavailable"}:raise Retryable(exc.code,exc.safe_message) from exc
            self.terminal(run_id,"failed",exc.safe_message,exc.code,duration_ms=duration())
        except Exception as exc:
            if current_claim.get():raise
            log.error("agent failure run=%s type=%s",run_id,type(exc).__name__)
            try: self.terminal(run_id,"failed","Investigation failed. Inspect the execution trace or try again.","internal_error",duration_ms=duration())
            except Exception: log.error("terminal persistence failed run=%s",run_id)
        finally:
            if self.slots:self.slots.release()
