from datetime import datetime
from sqlalchemy import String, Integer, DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
from app.models.entities import uid,now

class ImportBatch(Base):
    __tablename__="import_batches"
    __table_args__=(UniqueConstraint("tenant_id","id"),UniqueConstraint("tenant_id","source","digest"),
        ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]),
        Index("ix_import_batches_tenant_created","tenant_id","created_at"))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(ForeignKey("organizations.id"))
    actor_id:Mapped[str]=mapped_column(String(36))
    source:Mapped[str]=mapped_column(String(32))
    digest:Mapped[str]=mapped_column(String(64))
    state:Mapped[str]=mapped_column(String(16))
    row_count:Mapped[int]=mapped_column(Integer)
    order_count:Mapped[int]=mapped_column(Integer)
    customer_count:Mapped[int]=mapped_column(Integer)
    item_count:Mapped[int]=mapped_column(Integer)
    payment_count:Mapped[int]=mapped_column(Integer)
    shipment_count:Mapped[int]=mapped_column(Integer)
    skipped_count:Mapped[int]=mapped_column(Integer)
    errors:Mapped[list]=mapped_column(JSON)
    example_reference:Mapped[str|None]=mapped_column(String(32),nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)

class ImportedOrder(Base):
    __tablename__="imported_orders"
    __table_args__=(ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        ForeignKeyConstraint(["tenant_id","batch_id"],["import_batches.tenant_id","import_batches.id"]),
        UniqueConstraint("tenant_id","source","external_digest"),Index("ix_imported_orders_batch","batch_id"))
    order_id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String(36))
    batch_id:Mapped[str]=mapped_column(String(36))
    source:Mapped[str]=mapped_column(String(32))
    external_digest:Mapped[str]=mapped_column(String(64))
    content_digest:Mapped[str]=mapped_column(String(64))
