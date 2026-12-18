"""Strict normalized CSV; no names, email, addresses or payment credentials accepted."""
from dataclasses import dataclass,field,asdict
from datetime import datetime,timezone
import csv,io,re,hashlib,json

MAX_FILE=5*1024*1024
MAX_ROWS=5000
MAX_ORDERS=2000
FIELDS=("order_id","customer_id","created_at","order_status","total_minor","currency","line_id","product","quantity","unit_minor","payment_method","payment_status","payment_minor","shipment_status","expected_at","shipment_updated_at")
REQUIRED=set(FIELDS[:6])
ORDER_STATUS={"processing","shipped","delayed","delivered","cancelled","unavailable"}
PAYMENT_STATUS={"recorded","captured","failed","pending","reversed"}
SHIPMENT_STATUS={"shipped","delayed","delivered","delivered_late","cancelled"}
CURRENCIES={"INR","BRL","USD","EUR","GBP"}
KEY=re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")
MAX_MINOR=2_000_000_000

@dataclass
class Record:
    source_id:str
    customer_id:str
    created_at:datetime
    status:str
    total_minor:int
    currency:str
    payment:tuple|None=None
    shipment:tuple|None=None
    items:dict=field(default_factory=dict)
    row:int=0
    def fingerprint(self):
        d=asdict(self);d.pop("row")
        return hashlib.sha256(json.dumps(d,sort_keys=True,default=str,separators=(",",":")).encode()).hexdigest()

@dataclass
class Parsed:
    digest:str
    rows:int=0
    records:dict=field(default_factory=dict)
    errors:list=field(default_factory=list)
    def error(self,row,msg):
        if len(self.errors)<25:self.errors.append({"row":row,"message":msg})

def integer(s,name,low=0,high=MAX_MINOR):
    if not s or len(s)>10 or not s.isascii() or not s.isdecimal() or not low<=int(s)<=high:raise ValueError(f"{name}: invalid integer")
    return int(s)
def stamp(s,name):
    try:
        dt=datetime.fromisoformat(s.replace("Z","+00:00"))
        if dt.tzinfo is None or not 1900<=dt.year<=2100:raise ValueError()
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError,OverflowError):raise ValueError(f"{name}: use ISO datetime with UTC offset") from None
def label(s,name,size):
    if not s or len(s)>size or any(ord(c)<32 or ord(c)==127 for c in s):raise ValueError(f"{name}: invalid label")
    return s
def parse(raw:bytes,currency:str)->Parsed:
    out=Parsed(hashlib.sha256(raw).hexdigest())
    if len(raw)>MAX_FILE:out.error(0,"CSV exceeds 5 MiB");return out
    try:
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        header=reader.fieldnames or []
        if len(header)!=len(set(header)) or not REQUIRED.issubset(header) or not set(header).issubset(FIELDS):
            out.error(1,"Unexpected or missing CSV columns. Use the normalized template; do not include personal data.");return out
        for rownum,r in enumerate(reader,2):
            out.rows+=1
            if out.rows>MAX_ROWS:out.error(rownum,"Maximum 5,000 rows per file");break
            try:
                if None in r or any(v is None for v in r.values()):raise ValueError("Column count does not match header")
                r={k:v.strip() for k,v in r.items()}
                get=lambda k:r.get(k,"")
                oid,cid=get("order_id"),get("customer_id")
                if not KEY.fullmatch(oid) or not KEY.fullmatch(cid):raise ValueError("Invalid external identifier")
                if get("currency")!=currency or currency not in CURRENCIES:raise ValueError("Currency does not match this workspace")
                if get("order_status") not in ORDER_STATUS:raise ValueError("Unknown order_status")
                order=Record(oid,cid,stamp(get("created_at"),"created_at"),get("order_status"),integer(get("total_minor"),"total_minor"),currency,row=rownum)
                pay=[get(k) for k in ("payment_method","payment_status","payment_minor")]
                if any(pay):
                    if not all(pay) or pay[1] not in PAYMENT_STATUS:raise ValueError("Invalid or incomplete payment fields")
                    order.payment=(label(pay[0],"payment_method",30),pay[1],integer(pay[2],"payment_minor"))
                ship=[get(k) for k in ("shipment_status","expected_at","shipment_updated_at")]
                if any(ship):
                    if not all(ship) or ship[0] not in SHIPMENT_STATUS:raise ValueError("Invalid or incomplete shipment fields")
                    order.shipment=(ship[0],stamp(ship[1],"expected_at"),stamp(ship[2],"shipment_updated_at"))
                item=[get(k) for k in ("line_id","product","quantity","unit_minor")]
                prior=out.records.get(oid)
                if prior:
                    if any(getattr(prior,k)!=getattr(order,k) for k in ("customer_id","created_at","status","total_minor","currency","payment","shipment")):
                        raise ValueError("Inconsistent repeated order fields")
                    order=prior
                if any(item):
                    if not all(item) or not KEY.fullmatch(item[0]):raise ValueError("Invalid or incomplete line item")
                    new=(label(item[1],"product",150),integer(item[2],"quantity",1,100000),integer(item[3],"unit_minor"))
                    if item[0] in order.items:
                        if order.items[item[0]]!=new:raise ValueError("Conflicting duplicate line_id")
                    else:order.items[item[0]]=new
                out.records[oid]=order
                if len(out.records)>MAX_ORDERS:out.error(rownum,"Maximum 2,000 orders per file");break
            except ValueError as e:
                out.error(rownum,str(e))
        if not out.records and not out.errors:out.error(1,"No order rows")
    except (UnicodeError,csv.Error):out.error(0,"Malformed UTF-8 CSV")
    return out
