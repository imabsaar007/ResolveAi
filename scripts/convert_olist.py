"""Convert user-downloaded Olist public CSVs to bounded ResolveAI historical batches.
No download, no raw customer contact/location, no review comments or card credentials.
"""
import argparse,csv,json
from collections import defaultdict,Counter
from decimal import Decimal,InvalidOperation
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError

FIELDS=("order_id","customer_id","created_at","order_status","total_minor","currency","line_id","product","quantity","unit_minor","payment_method","payment_status","payment_minor","shipment_status","expected_at","shipment_updated_at")
STATUS={"created":"processing","approved":"processing","invoiced":"processing","processing":"processing","shipped":"shipped","delivered":"delivered","canceled":"cancelled","unavailable":"unavailable"}
def read(root,filename,required):
    with (root/filename).open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if not set(required).issubset(reader.fieldnames or []):raise ValueError(f"Missing columns in {filename}")
        for r in reader:yield r
def amount(value):
    x=Decimal(value)*100
    if not x.is_finite() or x!=x.to_integral_value() or x<0 or x>2_000_000_000:raise ValueError("Invalid source amount")
    return int(x)
def convert(root,out,limit=2000,batch_orders=500,source_zone="America/Sao_Paulo"):
    zone=ZoneInfo(source_zone)
    def timestamp(value):
        if not value:return ""
        return datetime.fromisoformat(value).replace(tzinfo=zone).astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    customers={r["customer_id"]:r["customer_unique_id"] for r in read(root,"olist_customers_dataset.csv",["customer_id","customer_unique_id"])}
    items=defaultdict(list);payments=defaultdict(list)
    for r in read(root,"olist_order_items_dataset.csv",["order_id","order_item_id","product_id","price","freight_value"]):items[r["order_id"]].append(r)
    for r in read(root,"olist_order_payments_dataset.csv",["order_id","payment_type","payment_value"]):payments[r["order_id"]].append(r)
    products={}
    if (root/"olist_products_dataset.csv").is_file():
        products={r["product_id"]:r["product_category_name"] for r in read(root,"olist_products_dataset.csv",["product_id","product_category_name"])}
    if out.exists() and any(out.iterdir()):raise ValueError("Output directory must be empty to prevent accidental overwrite")
    out.mkdir(parents=True,exist_ok=True)
    counts=Counter();batch=[];batch_count=0
    def flush():
        nonlocal batch_count,batch
        if not batch:return
        batch_count+=1
        with (out/f"olist-{batch_count:04}.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(batch)
        batch=[]
    for r in read(root,"olist_orders_dataset.csv",["order_id","customer_id","order_status","order_purchase_timestamp","order_delivered_carrier_date","order_delivered_customer_date","order_estimated_delivery_date"]):
        if limit and counts["orders"]>=limit:break
        oid=r["order_id"];cid=customers.get(r["customer_id"]);status=STATUS.get(r["order_status"])
        if not cid or not status:counts["skipped_missing_customer_or_status"]+=1;continue
        try:
            lines=items[oid];pay=payments[oid]
            if not lines and not pay:counts["skipped_missing_amount"]+=1;continue
            payment_total=sum(amount(x["payment_value"]) for x in pay)
            total=sum(amount(x["price"])+amount(x["freight_value"]) for x in lines) if lines else payment_total
            if total>2_000_000_000 or payment_total>2_000_000_000:raise ValueError()
            created=timestamp(r["order_purchase_timestamp"])
            if not created:raise ValueError()
            base={"order_id":oid,"customer_id":cid,"created_at":created,"order_status":status,"total_minor":total,"currency":"BRL"}
            if not lines:counts["orders_using_payment_total"]+=1
            if pay:
                methods={x["payment_type"] for x in pay}
                base.update(payment_method=next(iter(methods)) if len(methods)==1 else "mixed",payment_status="recorded",payment_minor=payment_total)
            expected=timestamp(r["order_estimated_delivery_date"]);delivered=timestamp(r["order_delivered_customer_date"]);carrier=timestamp(r["order_delivered_carrier_date"])
            if expected and delivered and status=="delivered":
                base.update(shipment_status="delivered_late" if delivered>expected else "delivered",expected_at=expected,shipment_updated_at=delivered)
            elif expected and carrier and status=="shipped":
                base.update(shipment_status="shipped",expected_at=expected,shipment_updated_at=carrier)
            rows=[]
            for item in lines:
                pid=item["product_id"];category=products.get(pid) or "Uncategorized"
                rows.append({**base,"line_id":item["order_item_id"],"product":f"{category} / {pid[:12]}","quantity":1,"unit_minor":amount(item["price"])})
            if not rows:rows=[base]
            if len(rows)>5000:counts["skipped_excessive_lines"]+=1;continue
            if len(batch)+len(rows)>5000:flush()
            batch.extend(rows);counts["orders"]+=1;counts["rows"]+=len(rows)
            if counts["orders"]%batch_orders==0:flush()
        except (ValueError,InvalidOperation,OverflowError):
            counts["skipped_invalid_source_values"]+=1
    flush()
    summary={"source":"Olist Brazilian E-Commerce Public Dataset","source_url":"https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
        "currency":"BRL","assumed_source_timezone":source_zone,"batches":batch_count,**counts}
    (out/"conversion-summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    return summary
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_dir",type=Path);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--limit",type=int,default=2000,help="Maximum orders (0 for all)")
    p.add_argument("--batch-orders",type=int,default=500);p.add_argument("--source-timezone",default="America/Sao_Paulo")
    a=p.parse_args()
    if a.limit<0 or not 1<=a.batch_orders<=1000:p.error("Invalid batch size or limit")
    try:print(json.dumps(convert(a.source_dir,a.out,a.limit,a.batch_orders,a.source_timezone),indent=2))
    except ZoneInfoNotFoundError:p.error("Time zone data missing. On Windows: python -m pip install tzdata")
    except (ValueError,OSError) as e:p.error(str(e))
if __name__=="__main__":main()
