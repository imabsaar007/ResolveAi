from alembic import context
from sqlalchemy import create_engine, pool
from app.core.config import Settings
from app.core.database import Base
import app.models.entities
import app.models.agent
import app.models.knowledge
import app.models.approval
import app.models.task
import app.models.evaluation
import app.models.imports
target_metadata=Base.metadata
url=Settings.load().database_url
if context.is_offline_mode():
    context.configure(url=url,target_metadata=target_metadata,literal_binds=True,dialect_opts={"paramstyle":"named"})
    with context.begin_transaction(): context.run_migrations()
else:
    engine=create_engine(url,poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection,target_metadata=target_metadata)
        with context.begin_transaction(): context.run_migrations()
