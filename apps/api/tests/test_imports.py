"""Phase 9: synthetic test rows exercise real persistence, NOT an Olist data claim."""
import csv,io,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import httpx,pytest
from sqlalchemy import select,func
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import Settings
from app.core.database import Base
from app.models.entities import Organization,Customer,Order,Payment,Shipment,User
from app.models.imports import ImportBatch,ImportedOrder
from app.models.approval import Refund,Approval
from app.imports.parser import FIELDS,parse
from app.imports.provision import provision
from app.auth.security import hash_password
from app.agents.provider import OllamaProvider
from app.approvals.policy import assess
from app.seed import seed,PASSWORD
from test_agent import MockOllama,new,start,event_data

HIST_PW="HistoricalDemo!2026"
def fixture_csv(**changes):
    row={"order_id":"source-order-1","customer_id":"external-customer-1","created_at":"2018-01-01T09:00:00-03:00","order_status":"delayed","total_minor":"12345","currency":"BRL","line_id":"1","product":"electronics / product-1","quantity":"2","unit_minor":"5000","payment_method":"card","payment_status":"captured","payment_minor":"12345","shipment_status":"delayed","expected_at":"2018-01-03T00:00:00Z","shipment_updated_at":"2018-01-05T00:00:00Z"}
    row.update(changes)
    f=io.StringIO(newline="");w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(row)
    return f.getvalue().encode()
def login(c,slug="history",role="admin",password=HIST_PW):
    r=c.post("/api/v1/auth/login",json={"organization":slug,"email":f"{role}@{slug}.test","password":password})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["access_token"]}
def post(c,h,raw,preview=False,source="csv",confirmed=True):
    return c.post("/api/v1/imports"+("/preview" if preview else ""),headers=h,files={"file":("sample.csv",raw,"text/csv")},data={"source":source,"confirmed":str(confirmed).lower()})
@pytest.fixture
def setup(tmp_path):
    mock=MockOllama();provider=OllamaProvider("http://127.0.0.1:11434","qwen2.5:1.5b",timeout=2,transport=httpx.MockTransport(mock.handle))
    app=create_app(Settings(database_url=f"sqlite:///{tmp_path/'history.db'}",ollama_timeout_seconds=2,agent_timeout_seconds=12),agent_provider=provider)
    Base.metadata.create_all(app.state.engine);seed(app.state.session_factory)
    for slug in ("history","otherhistory"):
        provision(app.state.session_factory,slug,slug.title(),"admin@"+slug+".test",HIST_PW,"BRL")
    with app.state.session_factory() as db:
        org=db.scalar(select(Organization).where(Organization.slug=="history"))
        for role in ("operator","auditor"):
            db.add(User(tenant_id=org.id,role=role,name=role,email=role+"@history.test",password_hash=hash_password(HIST_PW)))
        db.commit()
    with TestClient(app) as c:yield app,c

def test_preview_import_money_provenance_and_agent_tools(setup):
    app,c=setup;h=login(c)
    pre=post(c,h,fixture_csv(),True);assert pre.status_code==200,pre.text
    assert pre.json()["valid"] and pre.json()["order_count"]==1
    assert c.get("/api/v1/orders",headers=h).json()["total"]==0
    res=post(c,h,fixture_csv());assert res.status_code==201,res.text
    b=res.json();assert b["state"]=="completed" and b["order_count"]==1 and b["customer_count"]==1
    orders=c.get("/api/v1/orders",headers=h).json()["items"];assert len(orders)==1
    order=orders[0];assert order["currency"]=="BRL" and order["created_at"].startswith("2018-01-01T12:")
    assert order["reference"]==b["example_reference"]
    detail=c.get("/api/v1/orders/"+order["id"],headers=h).json()
    assert detail["total_minor"]==12345 and detail["payment"]["amount_minor"]==12345 and detail["items"][0]["quantity"]==2 and detail["shipment"]["tracking"]=="Not provided"
    assert detail["customer"]["email"].endswith("@import.invalid") and "external-customer" not in str(detail)
    assert c.get("/api/v1/imports/"+b["id"],headers=h).json()["digest"]==b["digest"]
    stats=c.get("/api/v1/imports/summary",headers=h).json();assert stats["orders"]==1 and stats["late_shipments"]==1 and stats["recorded_payments_minor"]==12345
    overview=c.get("/api/v1/analytics",headers=h).json();assert overview["data_mode"]=="historical" and overview["activity_end"]=="2018-01-01" and overview["activity"][-1]["orders"]==1
    cid=new(c,h);run=start(c,h,cid,"Investigate order "+order["reference"])
    events=event_data(c.get(f"/api/v1/executions/{run}/stream",headers=h));assert events[-1]["event_type"]=="done"
    result=c.get(f"/api/v1/executions/{run}",headers=h).json()
    assert result["outcome"]=="answered" and "BRL 123.45" in result["result"] and order["reference"] in result["result"]
    assert {x["name"] for x in result["tools"]}>={"get_order","get_payment_status"}

def test_dedup_immutable_and_rejected_atomic(setup):
    app,c=setup;h=login(c);raw=fixture_csv()
    a=post(c,h,raw).json();b=post(c,h,raw).json()
    assert b["id"]==a["id"] and b["replayed"]
    # Same normalized order with different line endings/file bytes: semantic dedup.
    different=raw.replace(b"\r\n",b"\n");d=post(c,h,different).json()
    assert d["state"]=="completed" and d["skipped_count"]==1 and d["order_count"]==0
    bad=fixture_csv(total_minor="54321")
    rejected=post(c,h,bad).json();assert rejected["state"]=="rejected" and rejected["errors"]
    mixed=raw+fixture_csv(order_id="new-order",currency="INR").split(b"\n",1)[1]
    assert post(c,h,mixed,True).json()["valid"] is False
    assert post(c,h,mixed).json()["state"]=="rejected"
    assert c.get("/api/v1/orders",headers=h).json()["total"]==1

def test_roles_demo_and_cross_tenant_isolation(setup):
    app,c=setup;h=login(c);b=post(c,h,fixture_csv()).json();other=login(c,"otherhistory")
    assert c.get("/api/v1/imports/"+b["id"],headers=other).status_code==404
    assert c.get("/api/v1/orders",headers=other).json()["total"]==0
    audit=login(c,role="auditor");assert c.get("/api/v1/imports",headers=audit).status_code==200 and post(c,audit,fixture_csv()).status_code==403
    op=login(c,role="operator");assert c.get("/api/v1/imports",headers=op).status_code==403
    demo=login(c,"aurora",password=PASSWORD);assert post(c,demo,fixture_csv()).status_code==409
    assert post(c,h,fixture_csv(),confirmed=False).status_code==422
    assert post(c,h,fixture_csv(),True,source="olist").status_code==200
    assert c.get("/api/v1/orders",headers=demo).json()["total"]==12

def test_refund_refused_on_historical_even_matching_demo_policy(setup):
    app,c=setup;h=login(c);ref=post(c,h,fixture_csv()).json()["example_reference"]
    cid=new(c,h);run=start(c,h,cid,"Request refund "+ref)
    events=event_data(c.get(f"/api/v1/executions/{run}/stream",headers=h));assert events[-1]["event_type"]=="done"
    result=c.get(f"/api/v1/executions/{run}",headers=h).json()
    assert result["outcome"]=="refund_ineligible" and "Historical records" in result["result"]
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Approval))==0
        assert db.scalar(select(func.count()).select_from(Refund))==0
        assert db.scalar(select(Payment.status).join(Order,Order.id==Payment.order_id).where(Order.reference==ref))=="captured"

def test_parser_rejects_pii_fields_invalid_numbers_and_dates():
    for raw in (fixture_csv(total_minor="-1"),fixture_csv(created_at="2018-01-01"),fixture_csv(currency="INR"),fixture_csv(payment_method=""),fixture_csv().replace(b"customer_id,",b"customer_email,"),b"\xff\xfe"):
        assert parse(raw,"BRL").errors
    same=fixture_csv()+fixture_csv(line_id="2",product="second product").split(b"\n",1)[1]
    p=parse(same,"BRL");assert not p.errors and len(p.records["source-order-1"].items)==2
    bad=fixture_csv()+fixture_csv(line_id="1",product="different product").split(b"\n",1)[1]
    assert parse(bad,"BRL").errors

def test_olist_adapter_preserves_components_and_does_not_invent_capture(tmp_path):
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"scripts"))
    from convert_olist import convert
    root=tmp_path/"raw";root.mkdir()
    def write(name,body):(root/name).write_text(body,encoding="utf-8")
    write("olist_customers_dataset.csv","customer_id,customer_unique_id,customer_city\nc1,unique-c,private-city\n")
    write("olist_orders_dataset.csv","order_id,customer_id,order_status,order_purchase_timestamp,order_delivered_carrier_date,order_delivered_customer_date,order_estimated_delivery_date\no1,c1,delivered,2018-01-01 00:00:00,2018-01-02 00:00:00,2018-01-06 00:00:00,2018-01-04 00:00:00\n")
    write("olist_order_items_dataset.csv","order_id,order_item_id,product_id,price,freight_value\no1,1,p1,11.20,2.10\no1,2,p2,3.00,0.70\n")
    write("olist_order_payments_dataset.csv","order_id,payment_type,payment_value\no1,credit_card,10.00\no1,voucher,7.00\n")
    out=tmp_path/"converted";r=convert(root,out);assert r["orders"]==1 and r["rows"]==2
    content=(out/"olist-0001.csv").read_bytes();assert b"private-city" not in content
    p=parse(content,"BRL");assert not p.errors,p.errors
    o=p.records["o1"];assert o.total_minor==1700 and o.payment==("mixed","recorded",1700) and len(o.items)==2 and o.shipment[0]=="delivered_late"
