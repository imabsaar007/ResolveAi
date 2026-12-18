"""Live proxy/ingestion/search/agent integration; synthetic demo data only."""
import os,time,json
import httpx
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run():
    with httpx.Client(base_url=os.getenv("WEB_URL","http://127.0.0.1:3000"),timeout=120,trust_env=False) as c:
        a=c.post("/api/v1/auth/login",json={"organization":"aurora","email":"admin@aurora.test","password":"ResolveDemo!2026"})
        assert a.status_code==200,a.text
        h={"Authorization":"Bearer "+a.json()["access_token"]}
        base="/api/v1/knowledge"
        assert c.get(base+"/health",headers=h).json()["qdrant_available"]
        raw=(ROOT/"datasets/policies/aurora_returns.md").read_bytes()
        r=c.post(base+"/documents",headers=h,files={"file":("proxy-returns.md",raw)},data={"title":"Proxy smoke policy","audience":"tenant"})
        assert r.status_code==202,r.text
        d=r.json();doc=d["document_id"];job=d["job"]["id"]
        try:
            for i in range(180):
                state=c.get(base+"/jobs/"+job,headers=h).json()
                if state["status"] in ("failed","succeeded"):break
                time.sleep(.5)
            assert state["status"]=="succeeded",state
            for mode in ("hybrid","dense","keyword"):
                r=c.post(base+"/search",headers=h,json={"query":"Customers may request a refund for eligible merchandise within 30 days of delivery","mode":mode,"document_id":doc})
                assert r.status_code==200,r.text
                data=r.json();assert data["results"] and "30 days" in data["answer"],data
            cid=c.post("/api/v1/conversations",headers=h,json={"title":"Knowledge proxy smoke"}).json()["id"]
            r=c.post(f"/api/v1/conversations/{cid}/executions",headers=h,json={"message":"What is the refund eligibility policy?"})
            assert r.status_code==202,r.text
            run_id=r.json()["id"];events=[]
            with c.stream("GET",f"/api/v1/executions/{run_id}/stream",headers=h) as stream:
                assert stream.status_code==200
                for line in stream.iter_lines():
                    if line.startswith("data: "):events.append(json.loads(line[6:]))
            result=c.get(f"/api/v1/executions/{run_id}",headers=h).json()
            assert events[-1]["event_type"]=="done" and events[-1]["payload"]["status"]=="completed",events[-1]
            assert "[1]" in result["result"] and "30 days" in result["result"],result
            assert any(t["name"]=="search_knowledge_base" for t in result["tools"]),result["tools"]
            print(f"PASS proxy: real Qdrant, multipart upload, persisted job, three retrieval modes, policy agent citation, {len(events)} events.")
        finally:
            r=c.delete(base+"/documents/"+doc,headers=h)
            assert r.status_code==200 and r.json()["vector_cleanup_complete"],r.text
if __name__=="__main__":run()
