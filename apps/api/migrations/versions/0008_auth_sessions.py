"""Revocable session families; old refresh/access tokens require fresh sign-in."""
from alembic import op
import sqlalchemy as sa
revision="0008"
down_revision="0007"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table("auth_sessions",
        sa.Column("id",sa.String(36),primary_key=True),
        sa.Column("user_id",sa.String(36),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("created_at",sa.DateTime(),nullable=False),
        sa.Column("expires_at",sa.DateTime(),nullable=False),
        sa.Column("revoked_at",sa.DateTime(),nullable=True),
        sa.UniqueConstraint("id","user_id"))
    op.create_index("ix_auth_sessions_user_expiry","auth_sessions",["user_id","expires_at"])
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.add_column(sa.Column("session_id",sa.String(36),nullable=True))
        batch.create_foreign_key("fk_refresh_session_owner","auth_sessions",["session_id","user_id"],["id","user_id"])
        batch.create_index("ix_refresh_tokens_session_id",["session_id"])
    # Legacy records have no family and cannot be used again. Keep history.
    op.execute("UPDATE refresh_tokens SET revoked_at=CURRENT_TIMESTAMP WHERE revoked_at IS NULL AND session_id IS NULL")

def downgrade():
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.drop_index("ix_refresh_tokens_session_id")
        batch.drop_constraint("fk_refresh_session_owner",type_="foreignkey")
        batch.drop_column("session_id")
    op.drop_index("ix_auth_sessions_user_expiry",table_name="auth_sessions")
    op.drop_table("auth_sessions")
