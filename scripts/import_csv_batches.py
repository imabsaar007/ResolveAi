"""Authenticated loopback-only import client for converted historical CSV batches."""
import argparse,getpass,json,uuid
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit

class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path);p.add_argument("--slug",required=True);p.add_argument("--email",required=True)
    p.add_argument("--source",choices=["csv","olist"],default="olist");p.add_argument("--base-url",default="http://127.0.0.1:8000")
    p.add_argument("--confirm-historical",action="store_true")
    a=p.parse_args();u=urlsplit(a.base_url)
    if u.scheme!="http" or u.hostname not in {"localhost","127.0.0.1","::1"} or u.username or u.password or u.path not in {"","/"} or u.query or u.fragment:p.error("Loopback HTTP origin only")
    if not a.confirm_historical:p.error("Use --confirm-historical only for authorized historical data")
    paths=sorted(a.directory.glob("*.csv"))
    if not paths:p.error("No CSV files found")
    base=a.base_url.rstrip("/")+"/api/v1"
    auth=json.dumps({"organization":a.slug,"email":a.email,"password":getpass.getpass("Workspace password: ")}).encode()
    opener=build_opener(ProxyHandler({}),RejectRedirect())
    def request(path,body,headers):
        try:
            with opener.open(Request(base+path,data=body,headers=headers),timeout=120) as r:return json.load(r)
        except HTTPError as e:raise SystemExit(f"HTTP {e.code}: {e.read(1000).decode(errors='replace')}") from None
    session=request("/auth/login",auth,{"Content-Type":"application/json"})
    if session.get("data_mode")!="historical":raise SystemExit("Not a historical workspace")
    token=session["access_token"];total=0
    for path in paths:
        if path.stat().st_size>5*1024*1024:raise SystemExit(f"{path.name}: CSV exceeds 5 MiB")
        boundary=uuid.uuid4().hex
        def field(name,value):return f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
        body=field("source",a.source)+field("confirmed","true")+f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"batch.csv\"\r\nContent-Type: text/csv\r\n\r\n".encode()+path.read_bytes()+f"\r\n--{boundary}--\r\n".encode()
        r=request("/imports",body,{"Content-Type":"multipart/form-data; boundary="+boundary,"Authorization":"Bearer "+token})
        print(f"{path.name}: {r['state']}; inserted={r['order_count']}; skipped={r['skipped_count']}; replay={r['replayed']}; example={r['example_reference']}")
        if r["state"]!="completed":raise SystemExit(json.dumps(r["errors"],indent=2))
        total+=0 if r["replayed"] else r["order_count"]
    print(f"Imported {total} new orders. Existing source records are retained.")
if __name__=="__main__":main()
