"""Bounded local synthetic read-only HTTP benchmark; not a production capacity estimate."""
import argparse, asyncio, json, math, time
from collections import Counter, defaultdict
from pathlib import Path
import httpx
from release_smoke import local_url, login

ENDPOINTS=["/api/v1/orders?limit=10","/api/v1/customers?limit=10","/api/v1/analytics","/api/v1/console/summary","/api/v1/knowledge/documents"]
def percentile(values,p):
    return round(sorted(values)[max(0,math.ceil(len(values)*p)-1)],2)
async def run(args):
    with httpx.Client(base_url=args.base_url,timeout=10,trust_env=False) as c:
        headers=login(c,"aurora","admin")
        mode=c.get("/api/v1/reliability/status",headers=headers).json()["mode"]
    rows=defaultdict(list)
    counts=defaultdict(Counter)
    work=iter(range(args.requests))
    async with httpx.AsyncClient(base_url=args.base_url,headers=headers,timeout=10,trust_env=False,limits=httpx.Limits(max_connections=args.clients,max_keepalive_connections=args.clients)) as c:
        async def worker():
            for n in work:
                path=ENDPOINTS[n%len(ENDPOINTS)]
                t=time.perf_counter()
                try:status=str((await c.get(path)).status_code)
                except httpx.HTTPError:status="transport_error"
                rows[path].append((time.perf_counter()-t)*1000)
                counts[path][status]+=1
        t=time.perf_counter()
        await asyncio.gather(*(worker() for _ in range(args.clients)))
        duration=time.perf_counter()-t
    all_values=[v for row in rows.values() for v in row]
    errors=sum(n for count in counts.values() for status,n in count.items() if status!="200")
    def stats(values):return {"count":len(values),"p50_ms":percentile(values,.5),"p95_ms":percentile(values,.95),"p99_ms":percentile(values,.99),"max_ms":round(max(values),2)}
    report={"scope":"loopback synthetic demo; read-only endpoints; excludes login and model inference","task_mode":mode,"clients":args.clients,"requests":args.requests,"elapsed_seconds":round(duration,3),"requests_per_second":round(args.requests/duration,2),"errors":errors,"error_rate":errors/args.requests,"overall":stats(all_values),"endpoints":{k:{**stats(v),"statuses":dict(counts[k])} for k,v in rows.items()}}
    s=json.dumps(report,indent=2)
    print(s)
    if args.output:Path(args.output).write_text(s+"\n")
    return 1 if errors/args.requests>args.max_error_rate else 0
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url",type=local_url,default="http://127.0.0.1:3000")
    p.add_argument("--confirm-synthetic",action="store_true")
    p.add_argument("--clients",type=int,default=8)
    p.add_argument("--requests",type=int,default=120)
    p.add_argument("--max-error-rate",type=float,default=0)
    p.add_argument("--output")
    args=p.parse_args()
    if not args.confirm_synthetic or not 1<=args.clients<=16 or not 5<=args.requests<=1000 or not 0<=args.max_error_rate<=1:p.error("Confirm synthetic data; clients 1-16, requests 5-1000, error-rate 0-1")
    raise SystemExit(asyncio.run(run(args)))
if __name__=="__main__":main()
