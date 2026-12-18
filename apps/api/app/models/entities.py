from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Integer, DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Text, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base

def uid(): return str(uuid4())
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)

class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    data_mode: Mapped[str] = mapped_column(String(16), default="demo", server_default="demo")
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")

class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "id"), UniqueConstraint("tenant_id", "email"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email"), UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(["tenant_id","customer_id"], ["customers.tenant_id","customers.id"]),
        CheckConstraint("role IN ('admin','manager','operator','customer','auditor')"),
        CheckConstraint("(role = 'customer' AND customer_id IS NOT NULL) OR (role <> 'customer' AND customer_id IS NULL)"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(24))
    password_hash: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (UniqueConstraint("id","user_id"), Index("ix_auth_sessions_user_expiry","user_id","expires_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (ForeignKeyConstraint(["session_id","user_id"],["auth_sessions.id","auth_sessions.user_id"],name="fk_refresh_session_owner"), Index("ix_refresh_tokens_session_id","session_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("tenant_id","id"), UniqueConstraint("tenant_id","reference"),
        ForeignKeyConstraint(["tenant_id","customer_id"], ["customers.tenant_id","customers.id"]),
        CheckConstraint("total_minor >= 0"), Index("ix_orders_tenant_created","tenant_id","created_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    customer_id: Mapped[str] = mapped_column(String(36))
    reference: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    total_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        CheckConstraint("quantity > 0 AND unit_minor >= 0"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    order_id: Mapped[str] = mapped_column(String(36))
    product: Mapped[str] = mapped_column(String(150))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_minor: Mapped[int] = mapped_column(Integer)

class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]), UniqueConstraint("tenant_id","order_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    order_id: Mapped[str] = mapped_column(String(36))
    tracking: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    expected_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]), UniqueConstraint("tenant_id","order_id"), CheckConstraint("amount_minor >= 0"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(String(36))
    order_id: Mapped[str] = mapped_column(String(36))
    method: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(24))
    amount_minor: Mapped[int] = mapped_column(Integer)

class Ticket(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (ForeignKeyConstraint(["tenant_id","customer_id"],["customers.tenant_id","customers.id"]),
        ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        Index("ix_ticket_tenant_status","tenant_id","status"),
        CheckConstraint("status IN ('open','in_progress','escalated','resolved')"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    customer_id: Mapped[str] = mapped_column(String(36))
    order_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subject: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="open")
    priority: Mapped[str] = mapped_column(String(12), default="normal")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]), Index("ix_audit_tenant_created","tenant_id","created_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
