"""Durable, tenant- and user-owned Phase 2 agent records."""
from datetime import datetime
from typing import Any
from sqlalchemy import String, Integer, DateTime, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Text, Index, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
from app.models.entities import uid, now

class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id","user_id"],["users.tenant_id","users.id"]),
        UniqueConstraint("tenant_id","user_id","id"),
        Index("ix_conversations_owner_updated","tenant_id","user_id","updated_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(100), default="New investigation")
    last_reference: Mapped[str|None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class AgentExecution(Base):
    __tablename__ = "agent_executions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id","user_id","conversation_id"],["conversations.tenant_id","conversations.user_id","conversations.id"]),
        UniqueConstraint("tenant_id","id"),
        UniqueConstraint("conversation_id","active_marker"),
        CheckConstraint("status IN ('queued','running','completed','failed','cancelled')"),
        CheckConstraint("(status IN ('queued','running') AND active_marker = 1 AND active_marker IS NOT NULL) OR (status IN ('completed','failed','cancelled') AND active_marker IS NULL)"),
        Index("ix_agent_executions_owner_created","tenant_id","user_id","created_at"),
        Index("ix_agent_executions_tenant_created","tenant_id","created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    conversation_id: Mapped[str] = mapped_column(String(36))
    correlation_id: Mapped[str] = mapped_column(String(64))
    traceparent: Mapped[str|None] = mapped_column(String(55),nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    active_marker: Mapped[int|None] = mapped_column(Integer, default=1, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    model: Mapped[str] = mapped_column(String(100))
    intent: Mapped[str|None] = mapped_column(String(40), nullable=True)
    order_reference: Mapped[str|None] = mapped_column(String(32), nullable=True)
    outcome: Mapped[str|None] = mapped_column(String(24), nullable=True)
    result: Mapped[str|None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str|None] = mapped_column(String(48), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int|None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime|None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime|None] = mapped_column(DateTime, nullable=True)

class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id","execution_id"],["agent_executions.tenant_id","agent_executions.id"]),
        UniqueConstraint("execution_id","role"),
        CheckConstraint("role IN ('user','assistant')"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    execution_id: Mapped[str] = mapped_column(String(36), index=True)
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class AgentCheckpoint(Base):
    __tablename__ = "agent_checkpoints"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id","execution_id"],["agent_executions.tenant_id","agent_executions.id"]),
        UniqueConstraint("execution_id","sequence"),
        Index("ix_checkpoints_run_sequence","execution_id","sequence"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    execution_id: Mapped[str] = mapped_column(String(36))
    sequence: Mapped[int] = mapped_column(Integer)
    node: Mapped[str] = mapped_column(String(32))
    event_type: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str,Any]] = mapped_column(JSON)
    snapshot: Mapped[dict[str,Any]|None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class ToolInvocation(Base):
    __tablename__ = "tool_invocations"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id","execution_id"],["agent_executions.tenant_id","agent_executions.id"]),
        UniqueConstraint("execution_id","sequence"),
        CheckConstraint("status IN ('ok','not_found','error')"),
        Index("ix_tool_invocations_tenant_name_created","tenant_id","name","created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    execution_id: Mapped[str] = mapped_column(String(36), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(40))
    arguments: Mapped[dict[str,Any]] = mapped_column(JSON)
    result: Mapped[dict[str,Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
