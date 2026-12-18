"""Optional local read-only MCP stdio server. Trusted operator launches with access JWT."""
import asyncio,os,jwt
from mcp.server.stdio import stdio_server
from fastapi import HTTPException
from app.auth.security import decode_access
from app.core.config import Settings
from app.core.database import create_database
from app.models.entities import User,AuthSession,now
from sqlalchemy import select
from app.rag.service import KnowledgeService
from app.approvals.service import ApprovalService
from app.mcp_tools.server import make_server,Actor

async def main():
    settings=Settings.load();engine,factory=create_database(settings.database_url)
    token=os.environ.get("MCP_ACCESS_TOKEN")
    if not token:raise SystemExit("Set MCP_ACCESS_TOKEN to an authorized short-lived ResolveAI access JWT.")
    def actor():
        try:user_id,session_id=decode_access(token,settings)
        except jwt.PyJWTError:raise HTTPException(401,"Invalid or expired MCP access token") from None
        with factory() as db:
            session=db.scalar(select(AuthSession).where(AuthSession.id==session_id,AuthSession.user_id==user_id,AuthSession.revoked_at.is_(None),AuthSession.expires_at>now()))
            if not session:raise HTTPException(401,"MCP session expired or revoked")
            u=db.get(User,user_id)
            if not u:raise HTTPException(401,"Invalid MCP user")
            return Actor(u.tenant_id,u.id)
    actor()
    knowledge=KnowledgeService(factory,settings)
    server=make_server(factory,knowledge,ApprovalService(factory),actor)
    try:
        async with stdio_server() as (read,write):
            await server.run(read,write,server.create_initialization_options())
    finally:
        knowledge.vector.close();engine.dispose()
if __name__=="__main__":asyncio.run(main())
