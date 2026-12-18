import os
# Local-only core: do not enable external tracing even if a host environment contains a key.
os.environ["LANGSMITH_TRACING"]="false"
os.environ["LANGCHAIN_TRACING_V2"]="false"
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import timedelta
from threading import Lock
from time import monotonic
from uuid import uuid4
import re
import logging
import jwt
from fastapi import FastAPI, Depends, Request, Response, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, func, text, update
from sqlalchemy.exc import SQLAlchemyError
from app.core.config import Settings
from app.core.http_security import HTTPSecurity
from app.core.database import create_database
from app.models.entities import *
from app.schemas.contracts import Login, AuthOut, UserOut, TicketCreate, TicketUpdate
from app.auth.security import hash_password,verify_password,issue_access,decode_access,new_refresh,refresh_digest
from app.services.operations import scoped, find, page, serialize, order_details, audit, create_ticket,update_ticket
from app.agents.runtime import AgentRunner
from app.agents.routes import router_for
from app.rag.service import KnowledgeService
from app.rag.routes import router_for as knowledge_router
from app.approvals.service import ApprovalService
from app.approvals.routes import router_for as approval_router
from app.mcp_tools.server import MCPGateway
from app.workers.store import TaskStore,Dispatcher
from app.workers.cache import Cache
from app.workers.executor import TaskExecutor
from app.workers.routes import router_for as reliability_router
from app.console.routes import router_for as console_router
from app.observability import telemetry as obs
from app.evaluations.routes import router_for as evaluation_router
from app.imports.routes import router_for as import_router
from app.models.imports import ImportBatch

logger=logging.getLogger("resolveai")
PREFIX="/api/v1"
COOKIE="resolveai_refresh"
bearer=HTTPBearer(auto_error=False)

def create_app(settings=None,agent_provider=None,embedding_provider=None,vector_store=None,reranker=None,cache_client=None,task_publisher=None,celery_broker_override=None,start_dispatcher=True):
    settings=settings or Settings.load()
    obs.configure("resolveai-api")
    engine, factory=create_database(settings.database_url)
    store=TaskStore(factory,settings) if settings.task_mode=="celery" else None
    cache=Cache(settings,cache_client)
    knowledge=KnowledgeService(factory,settings,embedding_provider,vector_store,reranker,store,cache)
    approvals=ApprovalService(factory,settings.approval_minutes)
    gateway=MCPGateway(factory,knowledge,approvals)
    runner=AgentRunner(factory,settings,agent_provider,knowledge,gateway,approvals,store)
    executor=celery_app=publisher=dispatcher=None
    if store:
        from app.workers.celery_app import make_celery,CeleryPublisher
        executor=TaskExecutor(store,runner,knowledge)
        celery_app=make_celery(settings,executor,celery_broker_override)
        publisher=task_publisher or CeleryPublisher(celery_app)
        dispatcher=Dispatcher(store,publisher,approvals.expire_due)
    @asynccontextmanager
    async def lifespan(_):
        knowledge.start()
        runner.start()
        if dispatcher and start_dispatcher:dispatcher.start()
        try:
            yield
        finally:
            if dispatcher:dispatcher.stop()
            runner.stop()
            knowledge.stop()
            cache.close()
            engine.dispose()
    app=FastAPI(title="ResolveAI API",version="1.1.0",lifespan=lifespan,description="ResolveAI v1.1: local AI customer operations and historical imports.")
    app.state.task_store=store
    app.state.task_executor=executor
    app.state.task_publisher=publisher
    app.state.celery=celery_app
    app.state.cache=cache
    app.state.engine=engine
    app.state.session_factory=factory
    app.state.agent_runner=runner
    app.state.knowledge=knowledge
    app.state.approvals=approvals
    app.state.mcp_gateway=gateway
    dummy=hash_password("not-a-user-password")
    login_attempts=defaultdict(deque)
    lock=Lock()

    @app.middleware("http")
    async def correlation(request:Request, call_next):
        incoming=request.headers.get("x-request-id","")
        request.state.correlation_id=incoming if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",incoming) else uuid4().hex
        start=monotonic()
        with obs.span("http.request",stage=False,root=True) as span:
            status=500
            try:
                response=await call_next(request)
                status=response.status_code
                response.headers["X-Request-ID"]=request.state.correlation_id
                response.headers["Cache-Control"]="no-store"
                response.headers["X-Content-Type-Options"]="nosniff"
                trace_id=obs.trace_id(obs.capture())
                if trace_id:response.headers["X-Trace-ID"]=trace_id
                return response
            finally:
                route=request.scope.get("route")
                template=route.path if route else "unmatched"
                elapsed=monotonic()-start
                obs.record_http(request.method,template,status,elapsed)
                if span:
                    from opentelemetry.trace import Status,StatusCode
                    span.set_attribute("http.route",template)
                    span.set_attribute("http.response.status_code",status)
                    if status>=500:span.set_status(Status(StatusCode.ERROR))
                logger.info("request method=%s route=%s status=%s elapsed_ms=%.1f id=%s",request.method,template,status,elapsed*1000,request.state.correlation_id)


    app.add_middleware(HTTPSecurity,origins=settings.browser_origins)

    @app.exception_handler(HTTPException)
    async def http_error(request,exc):
        return JSONResponse(status_code=exc.status_code,content={"detail":exc.detail,"request_id":request.state.correlation_id},headers=exc.headers)
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        return JSONResponse(status_code=422,content={"detail":"Invalid request","errors":[{"field":".".join(map(str,e["loc"])),"message":e["msg"]} for e in exc.errors()],"request_id":request.state.correlation_id})
    @app.exception_handler(SQLAlchemyError)
    async def db_error(request,exc):
        logger.error("Database failure id=%s type=%s",request.state.correlation_id,type(exc).__name__)
        return JSONResponse(status_code=503,content={"detail":"Database unavailable or transaction failed","request_id":request.state.correlation_id})

    def db_session():
        with factory() as db:
            try: yield db
            except BaseException:
                db.rollback(); raise

    def current_user(request:Request,credentials:HTTPAuthorizationCredentials|None=Depends(bearer),db=Depends(db_session)):
        if credentials is None: raise HTTPException(401,"Sign in required",headers={"WWW-Authenticate":"Bearer"})
        try: uid_,sid=decode_access(credentials.credentials,settings)
        except jwt.PyJWTError: raise HTTPException(401,"Invalid or expired access token")
        auth_session=db.scalar(select(AuthSession).where(AuthSession.id==sid,AuthSession.user_id==uid_,AuthSession.revoked_at.is_(None),AuthSession.expires_at>now()))
        if not auth_session:raise HTTPException(401,"Session expired or revoked")
        user=db.get(User,uid_)
        if not user: raise HTTPException(401,"Invalid user")
        request.state.auth_session_id=sid
        return user

    def allowed(*roles):
        def check(user=Depends(current_user)):
            if user.role not in roles: raise HTTPException(403,"Permission denied")
            return user
        return check

    def auth_result(db,user,response,session=None):
        if session is None:
            session=AuthSession(user_id=user.id,expires_at=now()+timedelta(days=settings.refresh_days))
            db.add(session);db.flush()
        raw,digest=new_refresh()
        db.add(RefreshToken(user_id=user.id,session_id=session.id,digest=digest,expires_at=session.expires_at))
        org=db.get(Organization,user.tenant_id)
        db.commit()
        lifetime=max(0,int((session.expires_at-now()).total_seconds()))
        response.set_cookie(COOKIE,raw,httponly=True,secure=settings.cookie_secure,samesite="strict",path=PREFIX+"/auth",max_age=lifetime)
        return AuthOut(access_token=issue_access(user.id,session.id,settings),user=UserOut.model_validate(user),organization=org.name,data_mode=org.data_mode,currency=org.currency)

    def lock_session(db,token):
        # A write locks the family across refresh and logout on both PostgreSQL and SQLite.
        if not token or not token.session_id:return None
        result=db.execute(update(AuthSession).where(AuthSession.id==token.session_id,AuthSession.user_id==token.user_id,
              AuthSession.revoked_at.is_(None),AuthSession.expires_at>now()).values(expires_at=AuthSession.expires_at))
        if result.rowcount!=1:return None
        db.refresh(token)
        return db.get(AuthSession,token.session_id)

    def revoke_family(db,session,user,action,request):
        session.revoked_at=now()
        db.execute(update(RefreshToken).where(RefreshToken.session_id==session.id,RefreshToken.revoked_at.is_(None)).values(revoked_at=now()))
        if user:audit(db,user,action,user.id,request.state.correlation_id)
        db.commit()

    app.include_router(router_for(runner,db_session,current_user))
    app.include_router(knowledge_router(knowledge,db_session,current_user))
    app.include_router(approval_router(approvals,gateway,db_session,current_user))
    app.include_router(reliability_router(store,cache,db_session,current_user))
    app.include_router(console_router(db_session,current_user))
    app.include_router(evaluation_router(db_session,current_user))
    app.include_router(import_router(db_session,current_user))

    @app.get("/metrics",include_in_schema=False)
    def metrics():
        payload=obs.metrics()
        if not payload:raise HTTPException(404,"Metrics disabled")
        return Response(content=payload[0],headers={"Content-Type":payload[1]})

    @app.get("/health")
    def health(): return {"status":"ok","version":"1.0.0","task_mode":settings.task_mode}
    @app.get("/ready")
    def ready(db=Depends(db_session)):
        db.execute(select(AuthSession.id).limit(1))
        db.execute(select(ImportBatch.id).limit(1))
        return {"status":"ready","database":"connected"}

    @app.post(PREFIX+"/auth/login",response_model=AuthOut)
    def login(data:Login,request:Request,response:Response,db=Depends(db_session)):
        # Shared fixed-window limit when Valkey is reachable, plus the existing local sliding window.
        key=request.client.host if request.client else "unknown"
        if cache.login_allowed(key) is False:raise HTTPException(429,"Too many sign-in attempts; retry in one minute")
        t=monotonic()
        with lock:
            if len(login_attempts)>10000:
                for k in list(login_attempts):
                    if not login_attempts[k] or login_attempts[k][-1]<t-60: del login_attempts[k]
                if len(login_attempts)>10000: raise HTTPException(429,"Try again later")
            attempts=login_attempts[key]
            while attempts and attempts[0]<t-60: attempts.popleft()
            if len(attempts)>=20: raise HTTPException(429,"Too many sign-in attempts; retry in one minute")
            attempts.append(t)
        org=db.scalar(select(Organization).where(Organization.slug==data.organization.strip().lower()))
        user=db.scalar(select(User).where(User.tenant_id==org.id,User.email==data.email.strip().lower())) if org else None
        if not verify_password(data.password,user.password_hash if user else dummy) or not user:
            raise HTTPException(401,"Invalid organization, email or password")
        audit(db,user,"auth.login",user.id,request.state.correlation_id)
        return auth_result(db,user,response)

    @app.post(PREFIX+"/auth/refresh",response_model=AuthOut)
    def refresh(request:Request,response:Response,db=Depends(db_session)):
        raw=request.cookies.get(COOKIE)
        if not raw or len(raw)>256:raise HTTPException(401,"Refresh session missing or invalid")
        token=db.scalar(select(RefreshToken).where(RefreshToken.digest==refresh_digest(raw)))
        session=lock_session(db,token)
        if not session:raise HTTPException(401,"Refresh session invalid or expired")
        user=db.get(User,session.user_id)
        if token.revoked_at is not None:
            # A replay of a rotated token is treated as theft: revoke its entire session.
            revoke_family(db,session,user,"auth.refresh_replay",request)
            raise HTTPException(401,"Refresh session invalid or expired")
        if not user or token.expires_at<=now():raise HTTPException(401,"Refresh session invalid or expired")
        token.revoked_at=now()
        return auth_result(db,user,response,session)

    @app.post(PREFIX+"/auth/logout",status_code=204)
    def logout(request:Request,response:Response,db=Depends(db_session)):
        raw=request.cookies.get(COOKIE)
        if raw and len(raw)<=256:
            token=db.scalar(select(RefreshToken).where(RefreshToken.digest==refresh_digest(raw)))
            session=lock_session(db,token)
            if session:revoke_family(db,session,db.get(User,session.user_id),"auth.logout",request)
        response.delete_cookie(COOKIE,path=PREFIX+"/auth",secure=settings.cookie_secure,httponly=True,samesite="strict")

    @app.get(PREFIX+"/auth/me",response_model=UserOut)
    def me(user=Depends(current_user)): return user

    @app.get(PREFIX+"/organizations/current")
    def organization(db=Depends(db_session),user=Depends(current_user)):
        return serialize(db.get(Organization,user.tenant_id))

    @app.get(PREFIX+"/users")
    def users(db=Depends(db_session),user=Depends(allowed("admin","manager","auditor")),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=select(User).where(User.tenant_id==user.tenant_id)
        return {"items":[UserOut.model_validate(x) for x in db.scalars(stmt.order_by(User.name,User.id).limit(limit).offset(offset))],"total":db.scalar(select(func.count()).select_from(stmt.subquery()))}

    @app.get(PREFIX+"/customers")
    def customers(db=Depends(db_session),user=Depends(current_user),q:str=Query("",max_length=100),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=scoped(Customer,user)
        if q: stmt=stmt.where(Customer.name.icontains(q,autoescape=True)|Customer.email.icontains(q,autoescape=True))
        return page(db,stmt,Customer,limit,offset,Customer.name)

    @app.get(PREFIX+"/customers/{id}")
    def customer(id:str,db=Depends(db_session),user=Depends(current_user)):
        return serialize(find(db,Customer,user,id))

    @app.get(PREFIX+"/orders")
    def orders(db=Depends(db_session),user=Depends(current_user),q:str=Query("",max_length=100),status:str=Query("",max_length=24),customer_id:str|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=scoped(Order,user)
        if status: stmt=stmt.where(Order.status==status)
        if q: stmt=stmt.where(Order.reference.icontains(q,autoescape=True))
        if customer_id: stmt=stmt.where(Order.customer_id==customer_id)
        return page(db,stmt,Order,limit,offset,Order.created_at.desc())

    @app.get(PREFIX+"/orders/{id}")
    def order(id:str,db=Depends(db_session),user=Depends(current_user)):
        return order_details(db,user,id)

    @app.get(PREFIX+"/tickets")
    def tickets(db=Depends(db_session),user=Depends(current_user),status:str=Query("",max_length=24),q:str=Query("",max_length=100),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        stmt=scoped(Ticket,user)
        if status: stmt=stmt.where(Ticket.status==status)
        if q: stmt=stmt.where(Ticket.subject.icontains(q,autoescape=True))
        return page(db,stmt,Ticket,limit,offset,Ticket.updated_at.desc())

    @app.get(PREFIX+"/tickets/{id}")
    def ticket(id:str,db=Depends(db_session),user=Depends(current_user)): return serialize(find(db,Ticket,user,id))

    @app.post(PREFIX+"/tickets",status_code=201)
    def new_ticket(data:TicketCreate,request:Request,db=Depends(db_session),user=Depends(current_user)):
        return create_ticket(db,user,data,request.state.correlation_id)

    @app.patch(PREFIX+"/tickets/{id}")
    def change_ticket(id:str,data:TicketUpdate,request:Request,db=Depends(db_session),user=Depends(current_user)):
        return update_ticket(db,user,id,data.status,request.state.correlation_id)

    @app.get(PREFIX+"/audit")
    def logs(db=Depends(db_session),user=Depends(allowed("admin","manager","auditor")),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        return page(db,select(AuditLog).where(AuditLog.tenant_id==user.tenant_id),AuditLog,limit,offset,AuditLog.created_at.desc())

    @app.get(PREFIX+"/analytics")
    def analytics(db=Depends(db_session),user=Depends(current_user)):
        def count(stmt): return db.scalar(select(func.count()).select_from(stmt.subquery()))
        orders=scoped(Order,user)
        tickets=scoped(Ticket,user)
        cs=scoped(Customer,user)
        org=db.get(Organization,user.tenant_id)
        latest=db.scalar(orders.with_only_columns(func.max(Order.created_at))) if org.data_mode=="historical" else None
        anchor=latest or now()
        dates=[]
        for i in range(6,-1,-1):
            d=(anchor-timedelta(days=i)).replace(hour=0,minute=0,second=0,microsecond=0)
            dates.append({"date":d.date().isoformat(),"orders":count(orders.where(Order.created_at>=d,Order.created_at<d+timedelta(days=1))),"tickets":count(tickets.where(Ticket.created_at>=d,Ticket.created_at<d+timedelta(days=1)))})
        return {"data_mode":org.data_mode,"activity_end":anchor.date().isoformat(),"orders":count(orders),"customers":count(cs),"open_tickets":count(tickets.where(Ticket.status!="resolved")),"resolved_tickets":count(tickets.where(Ticket.status=="resolved")),"order_statuses":[{"status":v,"count":count(orders.where(Order.status==v))} for v in ["processing","shipped","delayed","delivered","cancelled","unavailable"] if org.data_mode=="historical" or v!="unavailable"],"activity":dates,
                "recent_tickets":[serialize(t) for t in db.scalars(tickets.order_by(Ticket.updated_at.desc()).limit(5))]}

    return app

app=create_app()
