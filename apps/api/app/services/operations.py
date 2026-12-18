from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.models.entities import Customer, Order, OrderItem, Shipment, Payment, Ticket, AuditLog, User, now
from app.schemas.contracts import TicketCreate

STAFF = {"admin", "manager", "operator", "auditor"}

def serialize(record):
    # Never use this for User or RefreshToken (credentials).
    return {c.name:getattr(record,c.name) for c in record.__table__.columns}

def scoped(model, user: User):
    stmt = select(model).where(model.tenant_id == user.tenant_id)
    if user.role == "customer":
        stmt = stmt.where((model.id if model is Customer else model.customer_id) == user.customer_id)
    return stmt

def find(db, model, user, id):
    obj = db.scalar(scoped(model,user).where(model.id==id))
    if obj is None: raise HTTPException(404,"Record not found")
    return obj

def page(db, stmt, model, limit, offset, order_by):
    count = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.order_by(order_by,model.id).limit(limit).offset(offset)).all()
    return {"items":[serialize(r) for r in rows],"total":count,"limit":limit,"offset":offset}

def order_details(db, user, id):
    order = find(db,Order,user,id)
    def children(model):
        return db.scalars(select(model).where(model.tenant_id==user.tenant_id,model.order_id==order.id)).all()
    customer = find(db,Customer,user,order.customer_id)
    shipments, payments=children(Shipment),children(Payment)
    return {**serialize(order),"customer":serialize(customer),"items":[serialize(x) for x in children(OrderItem)],"shipment":serialize(shipments[0]) if shipments else None,"payment":serialize(payments[0]) if payments else None}

def audit(db, user, action, resource_id=None, correlation_id=None):
    db.add(AuditLog(tenant_id=user.tenant_id,actor_id=user.id,action=action,resource_id=resource_id,correlation_id=correlation_id))

def create_ticket(db:Session,user:User,data:TicketCreate, correlation_id):
    if user.role not in {"admin","manager","operator","customer"}: raise HTTPException(403,"Write permission required")
    customer=find(db,Customer,user,data.customer_id)
    if data.order_id:
        order=find(db,Order,user,data.order_id)
        if order.customer_id!=customer.id: raise HTTPException(422,"Order does not belong to customer")
    ticket=Ticket(tenant_id=user.tenant_id,customer_id=customer.id,order_id=data.order_id,subject=data.subject,description=data.description,priority=data.priority)
    db.add(ticket); db.flush()
    audit(db,user,"ticket.created",ticket.id,correlation_id)
    db.commit()
    return serialize(ticket)

def update_ticket(db,user,id,status,correlation_id):
    if user.role not in {"admin","manager","operator"}: raise HTTPException(403,"Support staff permission required")
    ticket=find(db,Ticket,user,id)
    ticket.status=status; ticket.updated_at=now()
    audit(db,user,"ticket.status_changed",ticket.id,correlation_id)
    db.commit()
    return serialize(ticket)
