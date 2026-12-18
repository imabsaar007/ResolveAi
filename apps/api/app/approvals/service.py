"""Persistent pause and one-transaction decision/receipt. No payment gateway."""
import hashlib,json
from datetime import timedelta
from sqlalchemy import select,func,update
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from app.models.entities import User,Payment,now
from app.models.agent import AgentExecution,AgentCheckpoint,Message,ToolInvocation,Conversation
from app.models.approval import Approval,Refund,CustomerNotification
from app.approvals.policy import assess,action_args,REQUESTERS,REVIEWERS
from app.agents.graph import money
from app.services.operations import audit
from app.workers.lease import fence

def digest_for(a):
    return hashlib.sha256(json.dumps({"tenant":a.tenant_id,"id":a.id,"execution":a.execution_id,"requester":a.requester_id,"order_id":a.order_id,"amount_minor":a.amount_minor,"currency":a.currency,"action":a.action,"arguments":a.arguments,"evidence":a.evidence,"expires_at":a.expires_at.isoformat()},sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def append(db,run,node,event,payload,snapshot=None):
    seq=(db.scalar(select(func.max(AgentCheckpoint.sequence)).where(AgentCheckpoint.execution_id==run.id)) or 0)+1
    db.add(AgentCheckpoint(tenant_id=run.tenant_id,execution_id=run.id,sequence=seq,node=node,event_type=event,payload=payload,snapshot=snapshot))
def record_tool(db,run,name,args,result,status="ok"):
    seq=(db.scalar(select(func.max(ToolInvocation.sequence)).where(ToolInvocation.execution_id==run.id)) or 0)+1
    db.add(ToolInvocation(tenant_id=run.tenant_id,execution_id=run.id,sequence=seq,name=name,arguments=args,result=result,status=status,duration_ms=0))
    append(db,run,"approval","tool",{"name":name,"arguments":args,"result":result,"status":status,"duration_ms":0})
def finish(db,run,status,outcome,message,error=None):
    run.status=status;run.active_marker=None;run.outcome=outcome;run.result=message;run.error_code=error;run.finished_at=now()
    if run.started_at:run.duration_ms=int((run.finished_at-run.started_at).total_seconds()*1000)
    db.add(Message(tenant_id=run.tenant_id,execution_id=run.id,role="assistant",content=message))
    c=db.get(Conversation,run.conversation_id)
    if c:c.updated_at=now();c.last_reference=run.order_reference
    append(db,run,"resume","node_completed",{"label":"Resume from approval checkpoint","outcome":outcome})
    append(db,run,"render_response","delta",{"text":message})
    append(db,run,"terminal","done",{"status":status,"outcome":outcome,"error_code":error,"result":message,"duration_ms":run.duration_ms,"input_tokens":run.input_tokens,"output_tokens":run.output_tokens})
def receipt(db,a):
    r=db.scalar(select(Refund).where(Refund.tenant_id==a.tenant_id,Refund.approval_id==a.id))
    return None if not r else {"id":r.id,"status":r.status,"amount_minor":r.amount_minor,"currency":r.currency,"created_at":r.created_at.isoformat()+"Z","simulated":True}
def view(db,a):
    req=db.get(User,a.requester_id);reviewer=db.get(User,a.reviewer_id) if a.reviewer_id else None
    return {"id":a.id,"execution_id":a.execution_id,"action":a.action,"risk":"high","status":a.status,"reference":a.arguments["reference"],"amount_minor":a.amount_minor,"currency":a.currency,"arguments":a.arguments,"evidence":a.evidence,"digest":a.digest,"requester_id":a.requester_id,"requester":req.name if req else "Unavailable","reviewer":reviewer.name if reviewer else None,"created_at":a.created_at.isoformat()+"Z","expires_at":a.expires_at.isoformat()+"Z","decided_at":a.decided_at.isoformat()+"Z" if a.decided_at else None,"note":a.note,"receipt":receipt(db,a)}
def visible(user,a):
    return a.tenant_id==user.tenant_id and (user.role in REVIEWERS|{"auditor"} or user.id==a.requester_id)
def get_visible(db,user,id):
    a=db.get(Approval,id)
    if not a or not visible(user,a):raise HTTPException(404,"Approval not found")
    return a

class ApprovalService:
    def __init__(self,factory,minutes=30):self.factory=factory;self.minutes=minutes
    def propose(self,tenant,user_id,run_id,reference):
        self.expire_due()
        with self.factory() as db:
            fence(db,run_id)
            user=db.get(User,user_id);run=db.get(AgentExecution,run_id)
            if not user or user.tenant_id!=tenant or user.role not in REQUESTERS or not run or run.user_id!=user_id or run.tenant_id!=tenant:return {"found":False,"reason":"Not authorized."}
            # Lock/claim the running execution before proposal. SQL CAS also serializes SQLite writers.
            claimed=db.execute(update(AgentExecution).where(AgentExecution.id==run_id,AgentExecution.status=="running",AgentExecution.cancel_requested.is_(False),AgentExecution.outcome.is_distinct_from("awaiting_approval")).values(outcome="awaiting_approval"))
            if claimed.rowcount!=1:return {"found":False,"reason":"Execution unavailable."}
            eligible=assess(db,user,reference,lock=True)
            if not eligible.get("eligible"):db.rollback();return {"found":False,"reason":"Refund ineligible or order unavailable."}
            if db.scalar(select(Approval.id).where(Approval.order_id==eligible["order_id"],Approval.status=="pending")):db.rollback();return {"found":False,"reason":"An approval for this order is already pending."}
            a=Approval(tenant_id=tenant,requester_id=user_id,execution_id=run_id,order_id=eligible["order_id"],arguments=action_args(eligible),evidence=eligible,amount_minor=eligible["amount_minor"],currency=eligible["currency"],expires_at=now()+timedelta(minutes=self.minutes),digest="")
            db.add(a)
            try:
                db.flush();a.digest=digest_for(a)
                run.order_reference=reference
                result={"found":True,"approval_id":a.id,"status":"pending","digest":a.digest,"amount_minor":a.amount_minor,"currency":a.currency,"expires_at":a.expires_at.isoformat()+"Z"}
                record_tool(db,run,"propose_refund",{"reference":reference},result)
                run.result=f"Refund request for {reference}: {money(a.amount_minor,a.currency)}. Awaiting independent manager/admin approval. No payment has been changed."
                audit(db,user,"refund.proposed",a.id,run.correlation_id)
                append(db,run,"approval","paused",{"status":"awaiting_approval","approval_id":a.id,"result":run.result}, {"approval_id":a.id,"digest":a.digest,"reference":reference,"next":"review"})
                db.commit();return result
            except IntegrityError:
                db.rollback();return {"found":False,"reason":"A refund request for this order is already pending."}
    def expire_due(self):
        # Lazy expiry plus startup sweep. Compare-and-set serializes expiry with approval/cancel.
        with self.factory() as db:
            ids=db.scalars(select(Approval.id).where(Approval.status=="pending",Approval.expires_at<=now()).limit(200)).all()
        for id in ids:
            with self.factory() as db:
                changed=db.execute(update(Approval).where(Approval.id==id,Approval.status=="pending",Approval.expires_at<=now()).values(status="expired",pending_marker=None,decided_at=now(),note="Approval expired."))
                if changed.rowcount!=1:db.rollback();continue
                a=db.get(Approval,id);run=db.get(AgentExecution,a.execution_id);requester=db.get(User,a.requester_id)
                finish(db,run,"completed","refund_expired","Refund approval expired. No refund was executed.")
                if requester:audit(db,requester,"refund.expired",a.id,run.correlation_id)
                db.commit()
    def cancel(self,tenant,user_id,run_id):
        with self.factory() as db:
            a=db.scalar(select(Approval).where(Approval.tenant_id==tenant,Approval.execution_id==run_id,Approval.requester_id==user_id))
            if not a:return False
            changed=db.execute(update(Approval).where(Approval.id==a.id,Approval.status=="pending").values(status="cancelled",pending_marker=None,decided_at=now(),note="Cancelled by requester."))
            if changed.rowcount!=1:db.rollback();return False
            run=db.get(AgentExecution,run_id);user=db.get(User,user_id)
            finish(db,run,"cancelled","refund_cancelled","Refund request cancelled. No refund was executed.","cancelled")
            audit(db,user,"refund.cancelled",a.id,run.correlation_id);db.commit();return True
    def decide(self,tenant,user_id,id,digest,decision,note):
        self.expire_due()
        with self.factory() as db:
            reviewer=db.get(User,user_id)
            if not reviewer or reviewer.tenant_id!=tenant or reviewer.role not in REVIEWERS:raise HTTPException(403,"Independent admin or manager approval required")
            a=get_visible(db,reviewer,id)
            if a.requester_id==reviewer.id:raise HTTPException(403,"You cannot review your own request")
            if digest!=a.digest or digest_for(a)!=a.digest:raise HTTPException(409,"Action digest does not match the reviewed proposal")
            # Same approval replay returns the saved receipt only, never repeats a payment mutation.
            if a.status=="executed" and decision=="approve":return view(db,a)
            if a.status!="pending":raise HTTPException(409,"Approval is no longer pending")
            target={"approve":"executed","reject":"rejected","clarification":"clarification"}[decision]
            changed=db.execute(update(Approval).where(Approval.id==id,Approval.status=="pending",Approval.digest==digest,Approval.expires_at>now()).values(status=target,pending_marker=None,reviewer_id=user_id,decided_at=now(),note=note or None))
            if changed.rowcount!=1:
                db.rollback();a=get_visible(db,reviewer,id)
                if a.status=="executed" and decision=="approve":return view(db,a)
                raise HTTPException(409,"Approval changed or expired")
            db.refresh(a)
            run=db.get(AgentExecution,a.execution_id)
            if run.status!="running" or run.outcome!="awaiting_approval" or run.cancel_requested:raise HTTPException(409,"Execution is no longer awaiting approval")
            if decision!="approve":
                msg=("Refund request rejected." if decision=="reject" else "More information requested. Start a new request after clarification.")+" No refund was executed."
                finish(db,run,"completed","refund_"+target,msg)
                audit(db,reviewer,"refund."+target,a.id,run.correlation_id);db.commit();return view(db,a)
            # Revalidate actor permission, exact current DB facts, policy and payment before execution.
            requester=db.get(User,a.requester_id)
            e=assess(db,requester,a.arguments["reference"],lock=True) if requester and requester.tenant_id==tenant and requester.role in REQUESTERS else {}
            if not e.get("eligible") or action_args(e)!=a.arguments:
                a.status="blocked";a.note="Business state or authorization changed; submit a fresh request."
                finish(db,run,"completed","refund_blocked","Refund blocked because eligibility or the reviewed action changed. No refund was executed.")
                audit(db,reviewer,"refund.blocked",a.id,run.correlation_id);db.commit();return view(db,a)
            paid=db.execute(update(Payment).where(Payment.tenant_id==tenant,Payment.id==a.arguments["payment_id"],Payment.order_id==a.order_id,Payment.status=="captured",Payment.amount_minor==a.amount_minor).values(status="refunded"))
            if paid.rowcount!=1:raise HTTPException(409,"Payment state changed; no refund committed")
            r=Refund(tenant_id=tenant,approval_id=a.id,order_id=a.order_id,reviewer_id=user_id,payment_id=a.arguments["payment_id"],amount_minor=a.amount_minor,currency=a.currency)
            db.add(r);db.flush()
            message=f"Simulated refund succeeded for {a.arguments['reference']}: {money(a.amount_minor,a.currency)}. Receipt {r.id}. The local payment ledger was updated; no real money was transferred."
            db.add(CustomerNotification(tenant_id=tenant,customer_id=a.arguments["customer_id"],refund_id=r.id,content=message))
            result={"found":True,"refund_id":r.id,"status":"succeeded","amount_minor":r.amount_minor,"currency":r.currency,"simulated":True}
            record_tool(db,run,"execute_refund",{"approval_id":a.id,"digest":a.digest},result)
            finish(db,run,"completed","refund_executed",message)
            audit(db,reviewer,"refund.approved",a.id,run.correlation_id);audit(db,reviewer,"refund.executed",r.id,run.correlation_id)
            db.commit();return view(db,a)
