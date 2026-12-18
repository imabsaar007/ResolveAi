"""Opt-in trace propagation and tenant evaluation report history.

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa
revision="0007"
down_revision="0006"
branch_labels=None
depends_on=None

def upgrade():
    op.add_column("agent_executions",sa.Column("traceparent",sa.String(55),nullable=True))
    op.add_column("background_tasks",sa.Column("traceparent",sa.String(55),nullable=True))
    op.create_table("evaluation_reports",
        sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("tenant_id",sa.String(36),nullable=False),
        sa.Column("actor_id",sa.String(36),nullable=False),
        sa.Column("created_at",sa.DateTime(),nullable=False),
        sa.Column("report",sa.JSON(),nullable=False),
        sa.ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]))
    op.create_index("ix_eval_reports_tenant_created","evaluation_reports",["tenant_id","created_at"])

def downgrade():
    op.drop_index("ix_eval_reports_tenant_created",table_name="evaluation_reports")
    op.drop_table("evaluation_reports")
    with op.batch_alter_table("background_tasks") as b:b.drop_column("traceparent")
    with op.batch_alter_table("agent_executions") as b:b.drop_column("traceparent")
