"""Tenant-owned documents, immutable source versions, chunks and ingestion jobs."""
from datetime import datetime
from typing import Any
from sqlalchemy import String,Integer,DateTime,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Text,Index,JSON,LargeBinary
from sqlalchemy.orm import Mapped,mapped_column
from app.core.database import Base
from app.models.entities import uid,now

class Document(Base):
    __tablename__="documents"
    __table_args__=(UniqueConstraint("tenant_id","id"),
                    ForeignKeyConstraint(["tenant_id","created_by"],["users.tenant_id","users.id"]),
                    CheckConstraint("audience IN ('tenant','staff')"),
                    Index("ix_documents_tenant_updated","tenant_id","updated_at"))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    created_by:Mapped[str]=mapped_column(String(36))
    title:Mapped[str]=mapped_column(String(200))
    audience:Mapped[str]=mapped_column(String(10),default="staff")
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=now)

class DocumentVersion(Base):
    __tablename__="document_versions"
    __table_args__=(
        ForeignKeyConstraint(["tenant_id","document_id"],["documents.tenant_id","documents.id"],ondelete="CASCADE"),
        UniqueConstraint("tenant_id","document_id","id"),UniqueConstraint("tenant_id","id"),
        UniqueConstraint("document_id","number"),
        UniqueConstraint("document_id","pending_marker"),UniqueConstraint("document_id","current_marker"),
        CheckConstraint("status IN ('queued','running','active','superseded','failed')"),
        CheckConstraint("(status IN ('queued','running') AND pending_marker=1 AND pending_marker IS NOT NULL) OR (status IN ('active','superseded','failed') AND pending_marker IS NULL)"),
        CheckConstraint("(status='active' AND current_marker=1 AND current_marker IS NOT NULL) OR (status<>'active' AND current_marker IS NULL)"),
        Index("ix_versions_tenant_status","tenant_id","status"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    document_id:Mapped[str]=mapped_column(String(36))
    number:Mapped[int]=mapped_column(Integer)
    filename:Mapped[str]=mapped_column(String(200))
    extension:Mapped[str]=mapped_column(String(10))
    content_hash:Mapped[str]=mapped_column(String(64))
    raw:Mapped[bytes]=mapped_column(LargeBinary)
    status:Mapped[str]=mapped_column(String(16),default="queued")
    pending_marker:Mapped[int|None]=mapped_column(Integer,default=1,nullable=True)
    current_marker:Mapped[int|None]=mapped_column(Integer,nullable=True)
    chunk_size:Mapped[int]=mapped_column(Integer)
    overlap:Mapped[int]=mapped_column(Integer)
    strategy:Mapped[str]=mapped_column(String(16))
    embedding_model:Mapped[str]=mapped_column(String(100))
    embedding_dim:Mapped[int]=mapped_column(Integer)
    chunk_count:Mapped[int]=mapped_column(Integer,default=0)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    finished_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)

class DocumentChunk(Base):
    __tablename__="document_chunks"
    __table_args__=(
        ForeignKeyConstraint(["tenant_id","document_id","version_id"],["document_versions.tenant_id","document_versions.document_id","document_versions.id"],ondelete="CASCADE"),
        UniqueConstraint("version_id","ordinal"),
        Index("ix_chunks_tenant_version","tenant_id","version_id"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    document_id:Mapped[str]=mapped_column(String(36))
    version_id:Mapped[str]=mapped_column(String(36))
    ordinal:Mapped[int]=mapped_column(Integer)
    text:Mapped[str]=mapped_column(Text)
    tokens:Mapped[list[str]]=mapped_column(JSON)
    content_hash:Mapped[str]=mapped_column(String(64))
    page:Mapped[int|None]=mapped_column(Integer,nullable=True)
    section:Mapped[str|None]=mapped_column(String(200),nullable=True)
    start_char:Mapped[int]=mapped_column(Integer)
    end_char:Mapped[int]=mapped_column(Integer)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)

class IngestionJob(Base):
    __tablename__="ingestion_jobs"
    __table_args__=(
        ForeignKeyConstraint(["tenant_id","version_id"],["document_versions.tenant_id","document_versions.id"],ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]),
        UniqueConstraint("version_id"),CheckConstraint("status IN ('queued','running','succeeded','failed')"),
        Index("ix_ingestion_tenant_created","tenant_id","created_at"),
    )
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    version_id:Mapped[str]=mapped_column(String(36))
    actor_id:Mapped[str]=mapped_column(String(36))
    status:Mapped[str]=mapped_column(String(16),default="queued")
    stage:Mapped[str]=mapped_column(String(32),default="queued")
    progress:Mapped[int]=mapped_column(Integer,default=0)
    error_code:Mapped[str|None]=mapped_column(String(64),nullable=True)
    error_message:Mapped[str|None]=mapped_column(String(240),nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    finished_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
