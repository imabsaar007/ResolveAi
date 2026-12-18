"""HTTP smoke against local running seeded services through Next.js proxy."""
import os
import httpx
def run():
    with httpx.Client(base_url=os.getenv("WEB_URL","http://127.0.0.1:3000"),trust_env=False,timeout=10) as c:
        assert c.get("/api-ready").status_code==200
        assert c.get("/").status_code==200
        a=c.post("/api/v1/auth/login",json={"organization":"aurora","email":"admin@aurora.test","password":"ResolveDemo!2026"})
        assert a.status_code==200,a.text
        h={"Authorization":"Bearer "+a.json()["access_token"]}
        assert c.get("/api/v1/analytics",headers=h).json()["orders"]==12
        o=c.get("/api/v1/orders?q=AUR-1001",headers=h).json()["items"][0]
        d=c.get("/api/v1/orders/"+o["id"],headers=h).json()
        assert d["shipment"]["status"]=="delayed"
        t=c.post("/api/v1/tickets",headers=h,json={"customer_id":o["customer_id"],"order_id":o["id"],"subject":"Proxy smoke test","description":"Verify complete ticket flow","priority":"high"})
        assert t.status_code==201,t.text
        id_=t.json()["id"]
        assert c.patch("/api/v1/tickets/"+id_,headers=h,json={"status":"resolved"}).status_code==200
        assert any(r["resource_id"]==id_ and r["action"]=="ticket.status_changed" for r in c.get("/api/v1/audit",headers=h).json()["items"])
        assert c.post("/api/v1/auth/refresh").status_code==200
        assert c.post("/api/v1/auth/logout").status_code==204
        print("PASS live web/API proxy: health, login, analytics, order details, ticket create/update, audit, refresh and logout.")
if __name__=="__main__": run()
