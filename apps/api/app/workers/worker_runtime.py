"""Build dependencies lazily in the worker process, never run migrations or API startup."""
import os
os.environ["LANGSMITH_TRACING"]="false"
os.environ["LANGCHAIN_TRACING_V2"]="false"
from functools import lru_cache
from app.core.database import create_database
from app.workers.store import TaskStore
from app.workers.cache import Cache
from app.workers.executor import TaskExecutor
from app.rag.service import KnowledgeService
from app.agents.runtime import AgentRunner
from app.approvals.service import ApprovalService
from app.mcp_tools.server import MCPGateway

@lru_cache(maxsize=1)
def get_executor(settings):
    if settings.task_mode!="celery":raise RuntimeError("Worker requires TASK_MODE=celery")
    _,factory=create_database(settings.database_url)
    store=TaskStore(factory,settings)
    cache=Cache(settings)
    knowledge=KnowledgeService(factory,settings,task_store=store,cache=cache)
    approvals=ApprovalService(factory,settings.approval_minutes)
    gateway=MCPGateway(factory,knowledge,approvals)
    runner=AgentRunner(factory,settings,knowledge=knowledge,gateway=gateway,approvals=approvals,task_store=store)
    return TaskExecutor(store,runner,knowledge)
