"""Immutable action proposal, decision, unique simulated refund and notification."""
from datetime import datetime
from typing import Any
from sqlalchemy import String,Integer,DateTime,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Index,JSON,Text
from sqlalchemy.orm import Mapped,mapped_column
from app.core.database import Base
from app.models.entities import uid,now

class Approval(Base):
    __tablename__="approvals"
    __table_args__=(
        UniqueConstraint("tenant_id","id"),UniqueConstraint("execution_id"),
        UniqueConstraint("order_id","pending_marker"),
        ForeignKeyConstraint(["tenant_id","execution_id"],["agent_executions.tenant_id","agent_executions.id"]),
        ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        ForeignKeyConstraint(["tenant_id","requester_id"],["users.tenant_id","users.id"]),
        ForeignKeyConstraint(["tenant_id","reviewer_id"],["users.tenant_id","users.id"]),
        CheckConstraint("status IN ('pending','executed','rejected','clarification','expired','cancelled','blocked')"),
        CheckConstraint("(status='pending' AND pending_marker=1 AND pending_marker IS NOT NULL) OR (status<>'pending' AND pending_marker IS NULL)"),
        CheckConstraint("amount_minor>0"),
        Index("ix_approvals_tenant_status","tenant_id","status","created_at"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    execution_id:Mapped[str]=mapped_column(String(36))
    order_id:Mapped[str]=mapped_column(String(36))
    requester_id:Mapped[str]=mapped_column(String(36))
    reviewer_id:Mapped[str|None]=mapped_column(String(36),nullable=True)
    status:Mapped[str]=mapped_column(String(20),default="pending")
    pending_marker:Mapped[int|None]=mapped_column(Integer,default=1,nullable=True)
    action:Mapped[str]=mapped_column(String(40),default="execute_refund")
    arguments:Mapped[dict[str,Any]]=mapped_column(JSON)
    evidence:Mapped[dict[str,Any]]=mapped_column(JSON)
    digest:Mapped[str]=mapped_column(String(64))
    amount_minor:Mapped[int]=mapped_column(Integer)
    currency:Mapped[str]=mapped_column(String(3))
    note:Mapped[str|None]=mapped_column(Text,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    expires_at:Mapped[datetime]=mapped_column(DateTime)
    decided_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)

class Refund(Base):
    __tablename__="refunds"
    __table_args__=(
        UniqueConstraint("tenant_id","id"),UniqueConstraint("tenant_id","order_id"),UniqueConstraint("approval_id"),
        ForeignKeyConstraint(["tenant_id","approval_id"],["approvals.tenant_id","approvals.id"]),
        ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        ForeignKeyConstraint(["tenant_id","reviewer_id"],["users.tenant_id","users.id"]),
        CheckConstraint("amount_minor>0"),CheckConstraint("status='succeeded'"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    approval_id:Mapped[str]=mapped_column(String(36))
    order_id:Mapped[str]=mapped_column(String(36))
    reviewer_id:Mapped[str]=mapped_column(String(36))
    payment_id:Mapped[str]=mapped_column(String(36))
    amount_minor:Mapped[int]=mapped_column(Integer)
    currency:Mapped[str]=mapped_column(String(3))
    status:Mapped[str]=mapped_column(String(16),default="succeeded")
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)

class CustomerNotification(Base):
    __tablename__="customer_notifications"
    __table_args__=(
        UniqueConstraint("refund_id"),
        ForeignKeyConstraint(["tenant_id","refund_id"],["refunds.tenant_id","refunds.id"]),
        ForeignKeyConstraint(["tenant_id","customer_id"],["customers.tenant_id","customers.id"]),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    customer_id:Mapped[str]=mapped_column(String(36))
    refund_id:Mapped[str]=mapped_column(String(36))
    content:Mapped[str]=mapped_column(Text)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
