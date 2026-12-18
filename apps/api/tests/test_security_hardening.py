"""Phase 8 security regressions on a disposable synthetic app."""
import asyncio
import json
from datetime import timedelta,timezone
from io import BytesIO
import zipfile
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.core.config import Settings
from app.core.database import Base
from app.core.http_security import HTTPSecurity,MAX_JSON,MAX_UPLOAD,MAX_EVAL
from app.main import create_app
from app.models.entities import AuthSession,RefreshToken,AuditLog,now
from app.seed import seed,PASSWORD
from app.auth.security import refresh_digest
from app.rag.extract import validate_file
from app.rag.contracts import RAGFailure
from test_foundation import login

@pytest.fixture
def security_app(tmp_path):
    app=create_app(Settings(database_url=f"sqlite:///{tmp_path/'security.db'}"))
    Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
    with TestClient(app) as c:yield app,c

def test_logout_revokes_access_and_refresh_family(security_app):
    app,c=security_app;h=login(c)
    raw=c.cookies.get("resolveai_refresh")
    assert c.get("/api/v1/auth/me",headers=h).status_code==200
    r=c.post("/api/v1/auth/logout");assert r.status_code==204
    assert c.get("/api/v1/auth/me",headers=h).status_code==401
    c.cookies.set("resolveai_refresh",raw)
    assert c.post("/api/v1/auth/refresh").status_code==401
    with app.state.session_factory() as db:
        t=db.scalar(select(RefreshToken).where(RefreshToken.digest==refresh_digest(raw)))
        assert db.get(AuthSession,t.session_id).revoked_at and t.revoked_at

def test_replay_revokes_replacement_and_only_its_family(security_app):
    app,c=security_app;first=login(c);original=c.cookies.get("resolveai_refresh")
    r=c.post("/api/v1/auth/refresh");assert r.status_code==200
    replacement=c.cookies.get("resolveai_refresh");fresh={"Authorization":"Bearer "+r.json()["access_token"]}
    assert replacement!=original
    separate=login(c)
    c.cookies.clear();c.cookies.set("resolveai_refresh",original)
    assert c.post("/api/v1/auth/refresh").status_code==401
    assert c.get("/api/v1/auth/me",headers=first).status_code==401
    assert c.get("/api/v1/auth/me",headers=fresh).status_code==401
    assert c.get("/api/v1/auth/me",headers=separate).status_code==200
    c.cookies.clear();c.cookies.set("resolveai_refresh",replacement)
    assert c.post("/api/v1/auth/refresh").status_code==401
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action=="auth.refresh_replay"))==1

def test_absolute_session_expiry_and_legacy_tokens(security_app):
    app,c=security_app;h=login(c)
    raw=c.cookies.get("resolveai_refresh")
    with app.state.session_factory() as db:
        t=db.scalar(select(RefreshToken).where(RefreshToken.digest==refresh_digest(raw)))
        sid=t.session_id;uid=t.user_id
        session=db.get(AuthSession,sid);session.expires_at=now()-timedelta(seconds=1);db.commit()
    assert c.post("/api/v1/auth/refresh").status_code==401
    assert c.get("/api/v1/auth/me",headers=h).status_code==401
    ts=now().replace(tzinfo=timezone.utc)
    old=jwt.encode({"sub":uid,"iat":ts,"exp":ts+timedelta(minutes=10),"iss":"resolveai","aud":"resolveai-web","typ":"access"},Settings.jwt_secret,algorithm="HS256")
    assert c.get("/api/v1/auth/me",headers={"Authorization":"Bearer "+old}).status_code==401

def test_origin_policy_all_unsafe_and_headers(security_app):
    _,c=security_app
    data={"organization":"aurora","email":"admin@aurora.test","password":PASSWORD}
    for headers in ({"Origin":"https://untrusted.invalid"},{"Origin":"null"},{"Sec-Fetch-Site":"cross-site"},{"Origin":"http://localhost:3000.evil.invalid"}):
        r=c.post("/api/v1/auth/login",headers=headers,json=data)
        assert r.status_code==403 and "DENY"==r.headers["x-frame-options"] and r.headers["cache-control"]=="no-store"
        assert r.headers["x-request-id"]
    r=c.post("/api/v1/auth/login",headers={"Origin":"http://localhost:3000","Sec-Fetch-Site":"same-origin"},json=data)
    assert r.status_code==200 and "HttpOnly" in r.headers["set-cookie"] and "SameSite=strict" in r.headers["set-cookie"]
    assert c.post("/api/v1/auth/refresh",headers={"Origin":"https://untrusted.invalid"}).status_code==403
    assert c.post("/api/v1/auth/logout",headers={"Origin":"https://untrusted.invalid"}).status_code==403
    assert c.post("/api/v1/auth/refresh").status_code==200
    assert c.get("/health").headers["permissions-policy"]

def test_actual_wire_body_limits_without_content_length():
    async def call(path,chunks,headers=()):
        sent=[];reached=[]
        async def endpoint(scope,receive,send):
            reached.append(await receive())
            await send({"type":"http.response.start","status":204,"headers":[]});await send({"type":"http.response.body","body":b""})
        app=HTTPSecurity(endpoint,origins=["http://localhost:3000"])
        messages=iter({"type":"http.request","body":b,"more_body":i<len(chunks)-1} for i,b in enumerate(chunks))
        async def receive():return next(messages)
        async def send(message):sent.append(message)
        await app({"type":"http","method":"POST","path":path,"headers":list(headers)},receive,send)
        return sent[0]["status"],reached
    for path,limit in [("/api/v1/tickets",MAX_JSON),("/api/v1/evaluations",MAX_EVAL),("/api/v1/knowledge/documents",MAX_UPLOAD),("/api/v1/knowledge/documents/x/versions",MAX_UPLOAD)]:
        status,reached=asyncio.run(call(path,[b"a"*limit,b"x"]))
        assert status==413 and not reached
        status,reached=asyncio.run(call(path,[b"abc",b"def"]))
        assert status==204 and reached[0]["body"]==b"abcdef"
    assert asyncio.run(call("/api/v1/tickets",[b"a"*MAX_JSON,b"x"],[(b"content-length",b"1")]))[0]==413
    assert asyncio.run(call("/api/v1/tickets",[b"abc"],[(b"content-length",b"2")]))[0]==400
    assert asyncio.run(call("/api/v1/tickets",[b"abc"],[(b"content-encoding",b"gzip")]))[0]==415

def test_config_fail_closed():
    for origins in [("*",),("http://a.test/path",),("http://user:password@localhost",),("null",)]:
        with pytest.raises(ValueError):Settings(browser_origins=origins)
    with pytest.raises(ValueError):Settings(app_env="production")
    with pytest.raises(ValueError):Settings(app_env="production",jwt_secret="x"*40,cookie_secure=True)
    assert Settings(app_env="production",jwt_secret="x"*40,cookie_secure=True,browser_origins=("https://demo.example",))

def test_docx_traversal_and_duplicate_entries():
    for name in ("../danger.xml","/absolute.xml","word/../../evil.xml","word\\..\\evil.xml"):
        f=BytesIO()
        with zipfile.ZipFile(f,"w") as z:
            z.writestr("word/document.xml","<xml/>");z.writestr("[Content_Types].xml","<xml/>");z.writestr(name,"<xml/>")
        with pytest.raises(RAGFailure):validate_file("fake.docx",f.getvalue())
