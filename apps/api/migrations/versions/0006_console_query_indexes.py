"""Indexes supporting tenant-wide operations analytics.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
revision="0006"
down_revision="0005"
branch_labels=None
depends_on=None

def upgrade():
    op.create_index("ix_agent_executions_tenant_created","agent_executions",["tenant_id","created_at"])
    op.create_index("ix_tool_invocations_tenant_name_created","tool_invocations",["tenant_id","name","created_at"])

def downgrade():
    op.drop_index("ix_tool_invocations_tenant_name_created",table_name="tool_invocations")
    op.drop_index("ix_agent_executions_tenant_created",table_name="agent_executions")
