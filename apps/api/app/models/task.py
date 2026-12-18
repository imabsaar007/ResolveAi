"""SQL outbox + durable task state; broker messages contain only opaque IDs."""
from datetime import datetime
from sqlalchemy import String,Integer,DateTime,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Index,Boolean
from sqlalchemy.orm import Mapped,mapped_column
from app.core.database import Base
from app.models.entities import uid,now

class BackgroundTask(Base):
    __tablename__="background_tasks"
    __table_args__=(
        ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]),
        UniqueConstraint("kind","resource_id"),
        CheckConstraint("kind IN ('agent','ingestion')"),
        CheckConstraint("status IN ('queued','running','retry_wait','succeeded','dead','cancelled')"),
        CheckConstraint("attempts>=0 AND max_attempts>=1 AND attempts<=max_attempts"),
        CheckConstraint("(status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status<>'running' AND lease_token IS NULL AND lease_until IS NULL)"),
        Index("ix_tasks_dispatch","status","due_at","publish_after"),
        Index("ix_tasks_tenant_created","tenant_id","created_at"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    actor_id:Mapped[str]=mapped_column(String(36))
    kind:Mapped[str]=mapped_column(String(16))
    resource_id:Mapped[str]=mapped_column(String(36))
    traceparent:Mapped[str|None]=mapped_column(String(55),nullable=True)
    status:Mapped[str]=mapped_column(String(16),default="queued")
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    max_attempts:Mapped[int]=mapped_column(Integer)
    due_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    publish_after:Mapped[datetime]=mapped_column(DateTime,default=now)
    publishes:Mapped[int]=mapped_column(Integer,default=0)
    publish_failures:Mapped[int]=mapped_column(Integer,default=0)
    lease_token:Mapped[str|None]=mapped_column(String(36),nullable=True)
    lease_until:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    cancel_requested:Mapped[bool]=mapped_column(Boolean,default=False)
    error_code:Mapped[str|None]=mapped_column(String(64),nullable=True)
    dead_letter_published:Mapped[bool]=mapped_column(Boolean,default=False)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    finished_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
