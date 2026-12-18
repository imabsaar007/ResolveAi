import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.models.entities import Organization,Customer,Order,Ticket,AuditLog
from app.seed import seed,PASSWORD
from app.auth.security import hash_password,verify_password
from alembic.config import Config
from alembic import command

@pytest.fixture(scope="module")
def app(tmp_path_factory):
    path=tmp_path_factory.mktemp("resolveai")/"data.db"
    app=create_app(Settings(database_url=f"sqlite:///{path}"))
    Base.metadata.create_all(app.state.engine)
    seed(app.state.session_factory);seed(app.state.session_factory)
    yield app

@pytest.fixture
def client(app):
    with TestClient(app) as c: yield c

def login(c,org="aurora",role="admin"):
    r=c.post("/api/v1/auth/login",json={"organization":org,"email":f"{role}@{org}.test","password":PASSWORD})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["access_token"]}

def test_password_hash():
    hashed=hash_password("correct-password")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct-password",hashed)
    assert not verify_password("incorrect-password",hashed)

def test_health_and_auth(client):
    assert client.get("/health").status_code==200
    assert client.get("/ready").status_code==200
    assert client.get("/api/v1/orders").status_code==401
    r=client.post("/api/v1/auth/login",json={"organization":"aurora","email":"admin@aurora.test","password":"wrong"})
    assert r.status_code==401
    h=login(client)
    r=client.get("/api/v1/auth/me",headers=h)
    assert r.json()["role"]=="admin" and "password_hash" not in r.json()
    assert r.headers["x-request-id"]

def test_seed_is_idempotent(app):
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Organization))==2
        assert db.scalar(select(func.count()).select_from(Order))==24

def test_session_rotate_and_logout(client):
    login(client)
    cookie=client.cookies.get("resolveai_refresh")
    r=client.post("/api/v1/auth/refresh")
    assert r.status_code==200
    assert client.cookies.get("resolveai_refresh") != cookie
    current=client.cookies.get("resolveai_refresh")
    client.cookies.clear()
    client.cookies.set("resolveai_refresh",cookie)
    assert client.post("/api/v1/auth/refresh").status_code==401
    client.cookies.clear()
    client.cookies.set("resolveai_refresh",current)
    assert client.post("/api/v1/auth/logout").status_code==204
    client.cookies.clear()
    client.cookies.set("resolveai_refresh",current)
    assert client.post("/api/v1/auth/refresh").status_code==401

def test_tenant_isolation(client):
    a=login(client)
    b=login(client,"northstar")
    oa=client.get("/api/v1/orders",headers=a).json()
    ob=client.get("/api/v1/orders",headers=b).json()
    assert oa["total"]==ob["total"]==12
    foreign=ob["items"][0]
    assert client.get(f"/api/v1/orders/{foreign['id']}",headers=a).status_code==404
    assert client.get(f"/api/v1/customers/{foreign['customer_id']}",headers=a).status_code==404
    assert client.post("/api/v1/tickets",headers=a,json={"customer_id":foreign["customer_id"],"subject":"Foreign ticket","description":"Cross-tenant test"}).status_code==404
    assert client.get("/api/v1/orders?q=NOR-",headers=a).json()["total"]==0

def test_customer_scope(client):
    staff=login(client)
    cust=login(client,role="customer")
    own=client.get("/api/v1/auth/me",headers=cust).json()["customer_id"]
    own_orders=client.get("/api/v1/orders",headers=cust).json()
    assert own_orders["total"]==2
    foreign=next(x for x in client.get("/api/v1/orders",headers=staff).json()["items"] if x["customer_id"]!=own)
    assert client.get(f"/api/v1/orders/{foreign['id']}",headers=cust).status_code==404
    assert client.get("/api/v1/users",headers=cust).status_code==403
    assert client.get("/api/v1/audit",headers=cust).status_code==403
    assert client.get("/api/v1/analytics",headers=cust).json()["customers"]==1

def test_order_details_and_pagination(client):
    h=login(client)
    p=client.get("/api/v1/orders?limit=2&offset=2",headers=h).json()
    assert len(p["items"])==2 and p["total"]==12
    row=client.get("/api/v1/orders?q=AUR-1001",headers=h).json()["items"][0]
    detail=client.get(f"/api/v1/orders/{row['id']}",headers=h).json()
    assert detail["shipment"]["status"]=="delayed" and detail["payment"]["status"]=="captured"
    assert sum(i["quantity"]*i["unit_minor"] for i in detail["items"])==detail["total_minor"]

def test_ticket_workflow_and_audit(client):
    staff=login(client,role="operator")
    admin=login(client)
    cust=client.get("/api/v1/customers",headers=staff).json()["items"][0]
    initial=client.get("/api/v1/analytics",headers=staff).json()["open_tickets"]
    r=client.post("/api/v1/tickets",headers={**staff,"X-Request-ID":"test-ticket"},json={"customer_id":cust["id"],"subject":"Shipping investigation","description":"Please investigate status","priority":"high"})
    assert r.status_code==201,r.text
    tid=r.json()["id"]
    assert client.get("/api/v1/analytics",headers=staff).json()["open_tickets"]==initial+1
    auditor=login(client,role="auditor")
    assert client.patch(f"/api/v1/tickets/{tid}",headers=auditor,json={"status":"resolved"}).status_code==403
    assert client.patch(f"/api/v1/tickets/{tid}",headers=staff,json={"status":"resolved"}).status_code==200
    assert client.get("/api/v1/analytics",headers=staff).json()["open_tickets"]==initial
    rows=client.get("/api/v1/audit",headers=admin).json()["items"]
    assert any(x["resource_id"]==tid and x["action"]=="ticket.created" and x["correlation_id"]=="test-ticket" for x in rows)

def test_invalid_ticket_owner_and_payload(client):
    h=login(client)
    orders=client.get("/api/v1/orders",headers=h).json()["items"]
    a,b=orders[0],next(x for x in orders if x["customer_id"]!=orders[0]["customer_id"])
    r=client.post("/api/v1/tickets",headers=h,json={"customer_id":a["customer_id"],"order_id":b["id"],"subject":"Mismatch","description":"Mismatched customer"})
    assert r.status_code==422
    r=client.post("/api/v1/tickets",headers=h,json={"customer_id":a["customer_id"],"subject":"Invalid","description":"Extra field","tenant_id":"foreign"})
    assert r.status_code==422

def test_db_foreign_key_blocks_cross_tenant(app):
    with app.state.session_factory() as db:
        orgs=db.scalars(select(Organization)).all()
        c=db.scalar(select(Customer).where(Customer.tenant_id==orgs[1].id))
        db.add(Order(tenant_id=orgs[0].id,customer_id=c.id,reference="INVALID",status="processing",total_minor=100))
        with pytest.raises(IntegrityError): db.commit()
        db.rollback()
