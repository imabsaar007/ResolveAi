"""Trusted local operator only. Creates an empty, independent historical tenant."""
import argparse,getpass,re
from sqlalchemy import select
from app.core.config import Settings
from app.core.database import create_database
from app.models.entities import Organization,User
from app.auth.security import hash_password
from app.imports.parser import CURRENCIES

def provision(factory,slug,name,email,password,currency):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,63}",slug) or slug in {"aurora","northstar"}:raise ValueError("Choose a new lowercase workspace slug")
    if not 1<=len(name)<=120 or not re.fullmatch(r"[^@\s]+@[^@\s]+",email) or len(email)>254 or not 12<=len(password)<=128 or currency not in CURRENCIES:
        raise ValueError("Use a valid name, email, supported currency and password of at least 12 characters")
    with factory() as db:
        if db.scalar(select(Organization).where(Organization.slug==slug)):raise ValueError("Workspace already exists; no change made")
        org=Organization(slug=slug,name=name,data_mode="historical",currency=currency)
        db.add(org);db.flush()
        db.add(User(tenant_id=org.id,email=email.lower(),name="Historical data administrator",role="admin",password_hash=hash_password(password)))
        db.commit()
        return org.id

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--slug",required=True);p.add_argument("--name",required=True);p.add_argument("--email",required=True);p.add_argument("--currency",choices=sorted(CURRENCIES),required=True)
    a=p.parse_args();pw=getpass.getpass("New workspace password (12+ characters): ")
    if pw!=getpass.getpass("Confirm password: "):p.error("Passwords differ")
    engine,factory=create_database(Settings.load().database_url)
    try:
        provision(factory,a.slug,a.name,a.email,pw,a.currency)
    except ValueError as e:p.error(str(e))
    finally:engine.dispose()
    print("Historical workspace created. Sign in with your selected slug, email and password.")
if __name__=="__main__":main()
