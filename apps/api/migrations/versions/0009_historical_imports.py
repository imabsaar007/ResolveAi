"""Separate historical workspaces and atomic import provenance."""
from alembic import op
import sqlalchemy as sa
revision="0009"
down_revision="0008"
branch_labels=None
depends_on=None

def upgrade():
    op.add_column("organizations",sa.Column("data_mode",sa.String(16),server_default="demo",nullable=False))
    op.add_column("organizations",sa.Column("currency",sa.String(3),server_default="INR",nullable=False))
    op.create_table("import_batches",
        sa.Column("id",sa.String(36),primary_key=True),sa.Column("tenant_id",sa.String(36),sa.ForeignKey("organizations.id"),nullable=False),
        sa.Column("actor_id",sa.String(36),nullable=False),sa.Column("source",sa.String(32),nullable=False),
        sa.Column("digest",sa.String(64),nullable=False),sa.Column("state",sa.String(16),nullable=False),
        *[sa.Column(k,sa.Integer(),nullable=False) for k in ("row_count","order_count","customer_count","item_count","payment_count","shipment_count","skipped_count")],
        sa.Column("errors",sa.JSON(),nullable=False),sa.Column("example_reference",sa.String(32),nullable=True),
        sa.Column("created_at",sa.DateTime(),nullable=False),sa.UniqueConstraint("tenant_id","id"),
        sa.UniqueConstraint("tenant_id","source","digest"),
        sa.ForeignKeyConstraint(["tenant_id","actor_id"],["users.tenant_id","users.id"]))
    op.create_index("ix_import_batches_tenant_created","import_batches",["tenant_id","created_at"])
    op.create_table("imported_orders",
        sa.Column("order_id",sa.String(36),primary_key=True),sa.Column("tenant_id",sa.String(36),nullable=False),
        sa.Column("batch_id",sa.String(36),nullable=False),sa.Column("source",sa.String(32),nullable=False),
        sa.Column("external_digest",sa.String(64),nullable=False),sa.Column("content_digest",sa.String(64),nullable=False),
        sa.ForeignKeyConstraint(["tenant_id","order_id"],["orders.tenant_id","orders.id"]),
        sa.ForeignKeyConstraint(["tenant_id","batch_id"],["import_batches.tenant_id","import_batches.id"]),
        sa.UniqueConstraint("tenant_id","source","external_digest"))
    op.create_index("ix_imported_orders_batch","imported_orders",["batch_id"])

def downgrade():
    # Historical rows are retained; refusing downgrade prevents silently turning
    # historical records into refundable demo orders.
    raise RuntimeError("Historical workspace migration is intentionally forward-only; restore a verified pre-upgrade backup instead.")
