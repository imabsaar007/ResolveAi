"""Idempotent synthetic development fixture. Never run against real data."""
from datetime import timedelta
from sqlalchemy import select
from app.core.config import Settings
from app.core.database import create_database
from app.models.entities import *
from app.auth.security import hash_password

PASSWORD="ResolveDemo!2026"

def seed(factory):
    with factory() as db:
        for slug,name,prefix in [("aurora","Aurora Commerce","AUR"),("northstar","Northstar Retail","NOR")]:
            if db.scalar(select(Organization).where(Organization.slug==slug)): continue
            org=Organization(slug=slug,name=name); db.add(org);db.flush()
            customer_names=["Maya Sharma","Arjun Mehta","Sara Khan","Neha Rao","Rohan Sen","Aisha Bose"] if slug=="aurora" else ["Ella Park","Daniel Kim","Nia Patel","Alex Morgan","Sam Lee","Jordan Cruz"]
            clients=[]
            for i,n in enumerate(customer_names):
                c=Customer(tenant_id=org.id,name=n,email=f"customer{i+1}@{slug}.test",joined_at=now()-timedelta(days=35+i*9));db.add(c);clients.append(c)
            db.flush()
            encoded=hash_password(PASSWORD)
            for role,n in [("admin","Admin"),("manager","Support Manager"),("operator","Support Operator"),("auditor","Audit Reviewer"),("customer","Customer")]:
                db.add(User(tenant_id=org.id,name=clients[0].name if role=="customer" else f"{name.split()[0]} {n}",email=f"{role}@{slug}.test",role=role,password_hash=encoded,customer_id=clients[0].id if role=="customer" else None))
            catalog=[("Wireless headphones",399900),("Everyday backpack",249900),("Desk lamp",129900),("Mechanical keyboard",589900),("Water bottle",79900),("USB-C hub",189900)]
            statuses=["delayed","delivered","shipped","processing","delivered","cancelled","delivered","shipped","delayed","processing","delivered","delivered"]
            orders=[]
            for i,status in enumerate(statuses):
                title,amt=catalog[i%6]
                order=Order(tenant_id=org.id,customer_id=clients[i%6].id,reference=f"{prefix}-{1001+i}",status=status,total_minor=amt,currency="INR",created_at=now()-timedelta(days=i%7,hours=i))
                db.add(order);db.flush();orders.append(order)
                db.add(OrderItem(tenant_id=org.id,order_id=order.id,product=title,quantity=1,unit_minor=amt))
                if status not in {"cancelled","processing"}:
                    db.add(Shipment(tenant_id=org.id,order_id=order.id,tracking=f"SIM-{prefix}-{1001+i}",status=status,expected_at=now()+timedelta(days=-2 if status=="delayed" else 2),updated_at=now()-timedelta(hours=6)))
                db.add(Payment(tenant_id=org.id,order_id=order.id,method="UPI" if i%2 else "Card",status="failed" if i==9 else ("reversed" if status=="cancelled" else "captured"),amount_minor=amt))
            for i,(subject,status,p) in enumerate([("Order has not arrived","escalated","high"),("Request for return","open","normal"),("Tracking update needed","in_progress","normal"),("Payment receipt requested","resolved","low"),("Address change question","resolved","normal"),("Cancellation confirmation","resolved","low")]):
                order=orders[i]
                db.add(Ticket(tenant_id=org.id,customer_id=order.customer_id,order_id=order.id,subject=subject,description="Synthetic customer support case for local demonstration.",status=status,priority=p,created_at=now()-timedelta(days=i%5),updated_at=now()-timedelta(hours=i*4)))
            db.commit()

if __name__=="__main__":
    s=Settings.load()
    if s.app_env!="development": raise SystemExit("Development seed forbidden outside development")
    eng,factory=create_database(s.database_url)
    seed(factory);eng.dispose();print("Development data ready.")
