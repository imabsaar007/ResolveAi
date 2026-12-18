"""Validate then atomically insert a bounded batch. Existing source orders are immutable."""
import hashlib
from sqlalchemy import select,update,func
from app.models.entities import Organization,Customer,Order,OrderItem,Payment,Shipment,uid
from app.models.imports import ImportBatch,ImportedOrder
from app.services.operations import serialize,audit
from app.imports.parser import parse

def key(tenant,source,external):
    return hashlib.sha256(f"{tenant}\0{source}\0{external}".encode()).hexdigest()
def reference(digest):return f"HIST-{int(digest[:15],16)%10**12:012d}"
def chunks(values,n=400):
    values=list(values)
    for i in range(0,len(values),n):yield values[i:i+n]
def base_report(parsed):
    return {"digest":parsed.digest,"row_count":parsed.rows,"order_count":0,"customer_count":0,"item_count":0,"payment_count":0,"shipment_count":0,"skipped_count":0,"errors":parsed.errors,"example_reference":None}

def plan(db,org,source,parsed):
    report=base_report(parsed)
    if parsed.errors:return [],{},report
    known={}
    by_digest={key(org.id,source,o.source_id):o for o in parsed.records.values()}
    for group in chunks(by_digest):
        known.update({x.external_digest:x for x in db.scalars(select(ImportedOrder).where(ImportedOrder.tenant_id==org.id,ImportedOrder.source==source,ImportedOrder.external_digest.in_(group)))})
    new=[];refs={}
    for digest,o in by_digest.items():
        old=known.get(digest)
        if old:
            if old.content_digest!=o.fingerprint():parsed.error(o.row,"Existing source order differs; historical records cannot be overwritten.")
            else:report["skipped_count"]+=1
            continue
        ref=reference(digest)
        if ref in refs:parsed.error(o.row,"Reference collision; no records committed.")
        refs[ref]=o.row;new.append((digest,ref,o))
    for group in chunks(refs):
        for ref in db.scalars(select(Order.reference).where(Order.tenant_id==org.id,Order.reference.in_(group))):
            parsed.error(refs[ref],"Reference conflicts with an existing order.")
    if parsed.errors:return [],{},report
    customers={}
    for digest,ref,o in new:
        d=key(org.id,source,o.customer_id)
        if d not in customers or o.created_at<customers[d]:customers[d]=o.created_at
    emails={d+"@import.invalid":d for d in customers}
    existing={}
    for group in chunks(emails):
        for c in db.scalars(select(Customer).where(Customer.tenant_id==org.id,Customer.email.in_(group))):
            existing[emails[c.email]]=c
    report.update(order_count=len(new),customer_count=len(customers)-len(existing),
        item_count=sum(len(o.items) for _,_,o in new),payment_count=sum(o.payment is not None for _,_,o in new),
        shipment_count=sum(o.shipment is not None for _,_,o in new),example_reference=new[0][1] if new else None)
    return new,existing,report

def preview(db,org,source,raw):
    parsed=parse(raw,org.currency)
    _,_,report=plan(db,org,source,parsed)
    return {**report,"valid":not report["errors"]}

def commit(db,org,user,source,raw,request_id):
    parsed=parse(raw,org.currency)
    # Serialize every import within a workspace, including simultaneous replays.
    db.execute(update(Organization).where(Organization.id==org.id,Organization.data_mode=="historical").values(name=Organization.name))
    old=db.scalar(select(ImportBatch).where(ImportBatch.tenant_id==org.id,ImportBatch.source==source,ImportBatch.digest==parsed.digest))
    if old:return {**serialize(old),"replayed":True}
    new,existing,report=plan(db,org,source,parsed)
    batch=ImportBatch(tenant_id=org.id,actor_id=user.id,source=source,state="rejected" if report["errors"] else "completed",**report)
    db.add(batch);db.flush()
    if not report["errors"]:
        customers=existing.copy()
        for _,_,o in new:
            d=key(org.id,source,o.customer_id)
            c=customers.get(d)
            if c is None:
                c=Customer(id=uid(),tenant_id=org.id,name="Customer "+d[:12].upper(),email=d+"@import.invalid",joined_at=o.created_at)
                db.add(c);customers[d]=c
            elif o.created_at<c.joined_at:c.joined_at=o.created_at
        db.flush()
        pending=[];links=[];children=[]
        for digest,ref,o in new:
            order=Order(id=uid(),tenant_id=org.id,customer_id=customers[key(org.id,source,o.customer_id)].id,reference=ref,
                status=o.status,total_minor=o.total_minor,currency=o.currency,created_at=o.created_at)
            pending.append(order)
            links.append(ImportedOrder(order_id=order.id,tenant_id=org.id,batch_id=batch.id,source=source,external_digest=digest,content_digest=o.fingerprint()))
            for product,quantity,unit_minor in o.items.values():
                children.append(OrderItem(tenant_id=org.id,order_id=order.id,product=product,quantity=quantity,unit_minor=unit_minor))
            if o.payment:
                m,s,a=o.payment;children.append(Payment(tenant_id=org.id,order_id=order.id,method=m,status=s,amount_minor=a))
            if o.shipment:
                s,e,u=o.shipment;children.append(Shipment(tenant_id=org.id,order_id=order.id,status=s,tracking="Not provided",expected_at=e,updated_at=u))
        db.add_all(pending);db.flush();db.add_all(links+children)
    audit(db,user,"import."+batch.state,batch.id,request_id)
    db.commit()
    return {**serialize(batch),"replayed":False}

def stats(db,org):
    scope=Order.tenant_id==org.id
    orders=db.scalar(select(func.count()).select_from(Order).where(scope))
    total=db.scalar(select(func.coalesce(func.sum(Order.total_minor),0)).where(scope))
    paid=db.scalar(select(func.coalesce(func.sum(Payment.amount_minor),0)).where(Payment.tenant_id==org.id,Payment.status.in_(("recorded","captured"))))
    late=db.scalar(select(func.count()).select_from(Shipment).where(Shipment.tenant_id==org.id,Shipment.status.in_(("delivered_late","delayed"))))
    return {"orders":orders,"customers":db.scalar(select(func.count()).select_from(Customer).where(Customer.tenant_id==org.id)),
        "order_value_minor":total,"recorded_payments_minor":paid,"late_shipments":late,"currency":org.currency,
        "first_order":db.scalar(select(func.min(Order.created_at)).where(scope)),"last_order":db.scalar(select(func.max(Order.created_at)).where(scope))}
