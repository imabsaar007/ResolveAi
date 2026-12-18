"""Release HTTP/SSE smoke through the actual Next proxy. Synthetic fresh instance only."""
import argparse
import os
from urllib.parse import urlsplit
import httpx
import smoke_proxy, smoke_agent_proxy, smoke_rag_proxy, smoke_approval_proxy

def local_url(value):
    u=urlsplit(value)
    if u.scheme!="http" or u.hostname not in {"localhost","127.0.0.1","::1"} or u.username or u.password or u.path not in {"","/"} or u.query or u.fragment:
        raise argparse.ArgumentTypeError("Only a loopback HTTP origin is accepted")
    return value.rstrip("/")

def login(c,org,role):
    r=c.post("/api/v1/auth/login",json={"organization":org,"email":f"{role}@{org}.test","password":"ResolveDemo!2026"})
    r.raise_for_status()
    return {"Authorization":"Bearer "+r.json()["access_token"]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url",type=local_url,default="http://127.0.0.1:3000")
    p.add_argument("--confirm-synthetic",action="store_true")
    p.add_argument("--expect-task-mode",choices=["local","celery"],default="local")
    args=p.parse_args()
    if not args.confirm_synthetic:p.error("Requires --confirm-synthetic on fresh seeded disposable data; refund/ticket writes occur")
    os.environ["WEB_URL"]=args.base_url
    # Separate sessions for each smoke; each uses a fresh refresh family.
    smoke_proxy.run()
    smoke_agent_proxy.run()
    smoke_rag_proxy.run()
    smoke_approval_proxy.run()
    with httpx.Client(base_url=args.base_url,timeout=30,trust_env=False) as c:
        a=login(c,"aurora","admin")
        detail=c.get("/api/v1/orders?q=AUR-1001",headers=a).json()["items"][0]
        assert c.get("/api/v1/orders/"+detail["id"],headers=a).status_code==200
        status=c.get("/api/v1/reliability/status",headers=a).json()
        assert status["mode"]==args.expect_task_mode,status
        if args.expect_task_mode=="celery":
            assert status["cache"]["available"] and status["counts"]["succeeded"]>=2,status
        assert c.post("/api/v1/auth/refresh",headers={"Origin":"https://untrusted.example","Sec-Fetch-Site":"cross-site"}).status_code==403
        assert c.post("/api/v1/auth/logout").status_code==204
        assert c.get("/api/v1/auth/me",headers=a).status_code==401
        b=login(c,"northstar","admin")
        assert c.get("/api/v1/orders/"+detail["id"],headers=b).status_code==404
    print("PASS release: tenant isolation, CSRF origin refusal, immediate access-token revocation, configured queue/cache mode.")
if __name__=="__main__":main()
