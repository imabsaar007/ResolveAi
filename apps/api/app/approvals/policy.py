"""Versioned deterministic policy for synthetic delayed non-delivery only.
Untrusted uploaded documents never grant write authority.
"""
from datetime import timedelta
from sqlalchemy import select
from app.models.entities import Order,Payment,Shipment,Customer,Organization,now
from app.models.approval import Refund
from app.services.operations import scoped
POLICY_VERSION="demo-delayed-refund-v1"
POLICY_TEXT="Full captured payment only for a delayed order with a delayed shipment at least 24 hours overdue, matching order/payment amounts, and no existing refund. Independent admin/manager approval required. Simulated ledger only."
REQUESTERS={"admin","manager","operator","customer"}
REVIEWERS={"admin","manager"}
def assess(db,user,reference,lock=False):
    stmt=scoped(Order,user).where(Order.reference==reference)
    if lock:stmt=stmt.with_for_update()
    order=db.scalar(stmt)
    if not order:return {"found":False}
    def child(model):
        stmt=select(model).where(model.tenant_id==user.tenant_id,model.order_id==order.id)
        return db.scalar(stmt.with_for_update() if lock else stmt)
    payment=child(Payment);shipment=child(Shipment);refund=child(Refund)
    reasons=[]
    if db.get(Organization,user.tenant_id).data_mode!="demo":reasons.append("Historical records are read-only for refund actions; the demo refund policy does not apply.")
    if order.status!="delayed":reasons.append("Order is not delayed.")
    if not shipment or shipment.status!="delayed" or shipment.expected_at>now()-timedelta(hours=24):reasons.append("A delayed shipment at least 24 hours overdue is required.")
    if not payment or payment.status!="captured" or payment.amount_minor!=order.total_minor or payment.amount_minor<=0:reasons.append("Matching captured payment required.")
    if refund:reasons.append("This order already has a refund.")
    customer=db.get(Customer,order.customer_id)
    return {"found":True,"eligible":not reasons,"reasons":reasons,"reference":order.reference,"order_id":order.id,"customer_id":order.customer_id,"customer":customer.name,"amount_minor":payment.amount_minor if payment else 0,"currency":order.currency,
            "order_status":order.status,"payment_id":payment.id if payment else None,"payment_status":payment.status if payment else None,
            "shipment_status":shipment.status if shipment else None,"shipment_id":shipment.id if shipment else None,"expected_at":shipment.expected_at.isoformat()+"Z" if shipment else None,"shipment_updated_at":shipment.updated_at.isoformat()+"Z" if shipment else None,
            "policy_version":POLICY_VERSION,"policy_text":POLICY_TEXT}
def action_args(e):
    return {k:e[k] for k in ("reference","order_id","customer_id","payment_id","amount_minor","currency","order_status","payment_status","shipment_id","shipment_status","expected_at","shipment_updated_at","policy_version")}
