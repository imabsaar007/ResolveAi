"""Fencing token propagated through sync graph / MCP anyio calls."""
from contextvars import ContextVar
from dataclasses import dataclass
from sqlalchemy import update,select
from app.models.task import BackgroundTask
from app.models.entities import now

@dataclass(frozen=True)
class Claim:
    id:str
    token:str
    kind:str
    resource_id:str
    tenant_id:str
    actor_id:str
    attempt:int
    max_attempts:int
    exhausted:bool=False
    traceparent:str|None=None

current_claim:ContextVar[Claim|None]=ContextVar("resolveai_task_claim",default=None)
class LeaseLost(Exception):pass
class TaskCancelled(Exception):pass
class Retryable(Exception):
    def __init__(self,code,message="Temporary dependency failure."):
        self.code=code;self.safe_message=message;super().__init__(message)

def fence(db,resource_id=None,allow_cancel=False):
    """Lock/verify current claim in the same transaction as every domain write.
    UPDATE rather than SELECT FOR UPDATE also obtains the SQLite writer lock.
    """
    c=current_claim.get()
    if not c:return
    if resource_id is not None and c.resource_id!=resource_id:raise LeaseLost()
    changed=db.execute(update(BackgroundTask).where(BackgroundTask.id==c.id,BackgroundTask.lease_token==c.token,BackgroundTask.status=="running",BackgroundTask.lease_until>now()).values(updated_at=BackgroundTask.updated_at))
    if changed.rowcount!=1:raise LeaseLost()
    if not allow_cancel and db.scalar(select(BackgroundTask.cancel_requested).where(BackgroundTask.id==c.id)):raise TaskCancelled()
