"""Read-only tools with authorization independent of model outputs."""
from datetime import datetime, timezone
from sqlalchemy import select
from app.models.entities import User, Order, OrderItem, Shipment, Payment
from app.services.operations import scoped
from app.agents.contracts import OrderArgs, ToolName

TOOL_REGISTRY = {
    "get_order": "Read a permitted order's status, amount and creation date.",
    "get_shipment_status": "Read the recorded shipment status, tracking ID and expected date.",
    "get_payment_status": "Read the recorded payment status, method and amount; never payment credentials.",
    "get_order_items": "Read item names, quantities and prices for an authorized order.",
    "search_knowledge_base": "Retrieve relevant evidence from tenant-authorized knowledge documents.",
}
def utc_iso(value: datetime):
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00","Z")

def execute_tool(factory, tenant_id:str, user_id:str, name:ToolName, raw_args:dict) -> dict:
    if name not in TOOL_REGISTRY:
        raise ValueError("Unknown or write-capable tool")
    args=OrderArgs.model_validate(raw_args)
    with factory() as db:
        user=db.get(User,user_id)
        if not user or user.tenant_id!=tenant_id:
            return {"found":False}
        # Scope applies to every call, including child resource access.
        order=db.scalar(scoped(Order,user).where(Order.reference==args.reference))
        if order is None:
            return {"found":False}
        base={"found":True,"reference":order.reference,"currency":order.currency}
        if name=="get_order":
            return {**base,"status":order.status,"total_minor":order.total_minor,"created_at":utc_iso(order.created_at)}
        if name=="get_shipment_status":
            row=db.scalar(select(Shipment).where(Shipment.tenant_id==tenant_id,Shipment.order_id==order.id))
            return {**base,"shipment":None if row is None else {"status":row.status,"tracking":row.tracking,"expected_at":utc_iso(row.expected_at),"updated_at":utc_iso(row.updated_at)}}
        if name=="get_payment_status":
            row=db.scalar(select(Payment).where(Payment.tenant_id==tenant_id,Payment.order_id==order.id))
            return {**base,"payment":None if row is None else {"status":row.status,"method":row.method,"amount_minor":row.amount_minor}}
        if name=="get_order_items":
            rows=db.scalars(select(OrderItem).where(OrderItem.tenant_id==tenant_id,OrderItem.order_id==order.id).order_by(OrderItem.id).limit(21)).all()
            return {**base,"items":[{"product":r.product,"quantity":r.quantity,"unit_minor":r.unit_minor} for r in rows[:20]],"truncated":len(rows)>20}
        raise ValueError("Unknown tool")
