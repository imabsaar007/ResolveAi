"""HTTP/SSE smoke with a local running web+API and configured local model.

Use the TEST ONLY fixture if real Ollama is unavailable. No writes to business records.
"""
import os
import httpx,json
def run():
    with httpx.Client(base_url=os.getenv("WEB_URL","http://127.0.0.1:3000"),trust_env=False,timeout=120) as c:
        assert c.get("/api-ready").status_code==200
        a=c.post("/api/v1/auth/login",json={"organization":"aurora","email":"admin@aurora.test","password":"ResolveDemo!2026"})
        assert a.status_code==200,a.text
        h={"Authorization":"Bearer "+a.json()["access_token"]}
        assert c.get("/api/v1/agent/health",headers=h).json()["available"],"Local model not ready"
        cid=c.post("/api/v1/conversations",headers=h,json={"title":"Proxy agent smoke"}).json()["id"]
        r=c.post(f"/api/v1/conversations/{cid}/executions",headers=h,json={"message":"Investigate order AUR-1001"})
        assert r.status_code==202,r.text
        rid=r.json()["id"];events=[]
        with c.stream("GET",f"/api/v1/executions/{rid}/stream",headers=h) as stream:
            assert stream.status_code==200,stream.status_code
            for line in stream.iter_lines():
                if line.startswith("data: "): events.append(json.loads(line[6:]))
        assert events[-1]["event_type"]=="done",events
        assert events[-1]["payload"]["status"]=="completed",events[-1]
        result=c.get(f"/api/v1/executions/{rid}",headers=h).json()
        assert result["tools"] and "AUR-1001" in result["result"]
        assert "".join(e["payload"]["text"] for e in events if e["event_type"]=="delta")==result["result"]
        replay=c.get(f"/api/v1/executions/{rid}/stream?after={events[-2]['sequence']}",headers=h)
        assert replay.text.count("event: done")==1
        assert c.post("/api/v1/auth/logout").status_code==204
        print(f"PASS: proxy auth, real LangGraph, {len(events)} SSE events, tool trace, exact final response and cursor replay.")
if __name__=="__main__":run()
