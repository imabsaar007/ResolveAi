"""Simulated refund smoke through the built web proxy. Requires fresh seeded demo DB."""
import os,json
import httpx
def run():
    base=os.getenv("WEB_URL","http://127.0.0.1:3000")
    with httpx.Client(base_url=base,timeout=120,trust_env=False) as c:
        def login(role):
            r=c.post("/api/v1/auth/login",json={"organization":"aurora","email":f"{role}@aurora.test","password":"ResolveDemo!2026"})
            r.raise_for_status()
            return {"Authorization":"Bearer "+r.json()["access_token"]}
        customer=login("customer");manager=login("manager")
        cid=c.post("/api/v1/conversations",headers=customer,json={}).json()["id"]
        r=c.post(f"/api/v1/conversations/{cid}/executions",headers=customer,json={"message":"Request refund AUR-1001"});r.raise_for_status();run=r.json()["id"]
        events=[json.loads(l[6:]) for l in c.get(f"/api/v1/executions/{run}/stream",headers=customer).text.splitlines() if l.startswith("data: ")]
        assert events[-1]["event_type"]=="paused",events
        id=events[-1]["payload"]["approval_id"]
        a=c.get("/api/v1/approvals/"+id,headers=manager).json()
        assert a["status"]=="pending" and a["amount_minor"]==399900
        payload={"decision":"approve","digest":a["digest"],"note":"Verified synthetic shipment evidence."}
        assert c.post("/api/v1/approvals/"+id+"/decision",headers=customer,json=payload).status_code==403
        r=c.post("/api/v1/approvals/"+id+"/decision",headers=manager,json=payload);r.raise_for_status();receipt=r.json()["receipt"];assert receipt["simulated"]
        assert c.post("/api/v1/approvals/"+id+"/decision",headers=manager,json=payload).json()["receipt"]["id"]==receipt["id"]
        resumed=[json.loads(l[6:]) for l in c.get(f"/api/v1/executions/{run}/stream?after={events[-1]['sequence']}",headers=customer).text.splitlines() if l.startswith("data: ")]
        assert resumed[-1]["payload"]["outcome"]=="refund_executed"
        assert c.get("/api/v1/notifications",headers=customer).json()["total"]==1
        print("PASS proxy: MCP eligibility, SQL pause, independent approval, exact action receipt replay, resumed SSE, notification.")
if __name__=="__main__":run()
