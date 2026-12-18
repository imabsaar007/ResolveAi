"""Actual MCP SDK server and client. Identity and operation context are not tool arguments."""
import asyncio,logging
from datetime import timedelta
from dataclasses import dataclass
import anyio
from mcp.server.lowlevel import Server
from mcp.shared.memory import create_connected_server_and_client_session
from mcp import types
from fastapi import HTTPException
from sqlalchemy import select
from pydantic import ValidationError
from app.observability import telemetry as obs
from app.models.entities import User,Order,Customer
from app.services.operations import scoped
from app.agents.tools import execute_tool
from app.approvals.policy import assess
from app.mcp_tools.registry import REGISTRY
from app.rag.contracts import RAGFailure
log=logging.getLogger("resolveai.mcp")
@dataclass(frozen=True)
class Actor:
    tenant_id:str
    user_id:str
    context:str="read"
    execution_id:str|None=None

def make_server(factory,knowledge,approvals,actor_provider):
    server=Server("resolveai",version="0.4.0",instructions="Tenant-scoped commerce tools. Only trusted application contexts can propose or approve refunds.")
    def allowed(actor,spec,role):
        return role in spec.roles and (spec.context=="read" or spec.context==actor.context)
    def identity():
        actor=actor_provider()
        with factory() as db:
            u=db.get(User,actor.user_id)
            if not u or u.tenant_id!=actor.tenant_id:raise HTTPException(403,"Invalid tool identity")
            return actor,u.role
    @server.list_tools()
    async def list_tools():
        actor,role=await anyio.to_thread.run_sync(identity)
        return [types.Tool(name=name,description=spec.description,inputSchema=spec.input.model_json_schema(),outputSchema=spec.output.model_json_schema(),annotations=types.ToolAnnotations(readOnlyHint=spec.context=="read",destructiveHint=spec.context=="human",idempotentHint=True,openWorldHint=False),_meta={"resolveai":spec.public(name)}) for name,spec in REGISTRY.items() if allowed(actor,spec,role)]
    def dispatch(name,args):
        actor,role=identity()
        spec=REGISTRY.get(name)
        if not spec or not allowed(actor,spec,role):raise HTTPException(403,"Tool or context is not authorized")
        data=spec.input.model_validate(args)
        if name=="search_knowledge_base":
            evidence=knowledge.retriever.search(actor.tenant_id,actor.user_id,data)
            result={"found":evidence["status"]=="answered",**evidence}
        elif name in {"get_customer","check_refund_eligibility"}:
            with factory() as db:
                u=db.get(User,actor.user_id)
                if not u or u.tenant_id!=actor.tenant_id or u.role not in spec.roles:raise HTTPException(403,"Authorization changed")
                if name=="check_refund_eligibility":result=assess(db,u,data.reference)
                else:
                    o=db.scalar(scoped(Order,u).where(Order.reference==data.reference))
                    c=db.get(Customer,o.customer_id) if o else None
                    result={"found":True,"reference":o.reference,"customer":{"id":c.id,"name":c.name}} if c else {"found":False}
        elif name=="propose_refund":
            if not actor.execution_id:raise HTTPException(403,"Authenticated execution required")
            result=approvals.propose(actor.tenant_id,actor.user_id,actor.execution_id,data.reference)
        elif name=="execute_refund":
            result={"found":True,"approval":approvals.decide(actor.tenant_id,actor.user_id,data.approval_id,data.digest,"approve",data.note)}
        else:result=execute_tool(factory,actor.tenant_id,actor.user_id,name,data.model_dump())
        return spec.output.model_validate(result).model_dump(exclude_unset=True)
    @server.call_tool()
    async def call_tool(name,arguments):
        try:return await anyio.to_thread.run_sync(dispatch,name,arguments)
        except HTTPException as exc:return {"found":False,"error":str(exc.detail),"http_status":exc.status_code}
        except RAGFailure as exc:return {"found":False,"error":exc.safe_message,"http_status":503}
        except ValidationError:return {"found":False,"error":"Tool arguments or response failed validation.","http_status":422}
        except Exception as exc:
            log.warning("MCP dispatch failure tool=%s type=%s",name,type(exc).__name__)
            return {"found":False,"error":"Tool failed; verify the current operation state before retrying.","http_status":503}
    return server

class MCPGateway:
    def __init__(self,factory,knowledge,approvals):
        self.factory,self.knowledge,self.approvals=factory,knowledge,approvals
    @obs.instrument("mcp.call")
    def call(self,actor,name,args):
        spec=REGISTRY.get(name)
        if not spec:raise HTTPException(403,"Unknown tool")
        async def invoke():
            server=make_server(self.factory,self.knowledge,self.approvals,lambda:actor)
            async with create_connected_server_and_client_session(server,read_timeout_seconds=timedelta(seconds=spec.timeout)) as client:
                tools=await client.list_tools()
                if name not in {t.name for t in tools.tools}:return {"found":False,"error":"Tool or context is not authorized","http_status":403}
                result=await client.call_tool(name,args)
                if result.isError or not isinstance(result.structuredContent,dict):return {"found":False,"error":"MCP rejected the tool request or response.","http_status":422}
                return result.structuredContent
        result=asyncio.run(invoke())
        if result.get("error"):raise HTTPException(result.get("http_status",503),result["error"])
        return result
