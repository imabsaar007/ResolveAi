from datetime import datetime
from sqlalchemy import String,DateTime,JSON,ForeignKeyConstraint,Index
from sqlalchemy.orm import Mapped,mapped_column
from app.core.database import Base
from app.models.entities import uid,now

class EvaluationReport(Base):
    __tablename__="evaluation_reports"
    __table_args__=(ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]),
                    Index("ix_eval_reports_tenant_created","tenant_id","created_at"))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tenant_id:Mapped[str]=mapped_column(String(36))
    actor_id:Mapped[str]=mapped_column(String(36))
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
    report:Mapped[dict]=mapped_column(JSON)
