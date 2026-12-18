"use client";
import {useState} from "react";
import {useQuery,useQueryClient} from "@tanstack/react-query";
import {Database,FileSpreadsheet,CheckCircle2,AlertCircle,ArrowRight,RefreshCw,ShieldCheck,Package,Users,CreditCard,Truck} from "lucide-react";
import {api,Page,money,pretty,date} from "./client";

type Report={digest:string;row_count:number;order_count:number;customer_count:number;item_count:number;payment_count:number;shipment_count:number;skipped_count:number;errors:{row:number;message:string}[];example_reference:string|null};
type Preview=Report&{valid:boolean};
type Batch=Report&{id:string;source:string;state:string;created_at:string;replayed?:boolean};
type Summary={orders:number;customers:number;order_value_minor:number;recorded_payments_minor:number;late_shipments:number;currency:string;first_order:string|null;last_order:string|null};
const SOURCE_LIMIT=5*1024*1024;
const metrics=(r:Report)=>[["Orders",r.order_count],["New customers",r.customer_count],["Items",r.item_count],["Payments",r.payment_count],["Shipments",r.shipment_count],["Already imported",r.skipped_count]] as const;
function Errors({r}:{r:Report}){return r.errors.length?<div className="import-errors" role="alert"><strong><AlertCircle size={17}/> Validation failed. No business records committed.</strong><ul>{r.errors.map((e,i)=><li key={i}>{e.row?"Row "+e.row+": ":""}{e.message}</li>)}</ul><small>Up to 25 issues shown. Correct your CSV and validate again.</small></div>:null}
function ReportDetail({r}:{r:Report}){return <><div className="import-metrics">{metrics(r).map(([label,n])=><div key={label}><span>{label}</span><strong>{n.toLocaleString()}</strong></div>)}</div><Errors r={r}/>{r.example_reference&&<div className="import-reference"><span>Example order reference</span><code>{r.example_reference}</code></div>}</>}
export default function DataImports({role,currency,historical,onOrders}:{role:string;currency:string;historical:boolean;onOrders:()=>void}){
 const qc=useQueryClient(),canWrite=["admin","manager"].includes(role)&&historical;
 const [file,setFile]=useState<File|null>(null),[source,setSource]=useState("csv"),[preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Batch|null>(null),[busy,setBusy]=useState<"validate"|"import"|null>(null),[error,setError]=useState(""),[confirm,setConfirm]=useState(false),[offset,setOffset]=useState(0),[selected,setSelected]=useState<string|null>(null);
 const summary=useQuery({queryKey:["import-summary"],queryFn:()=>api<Summary>("/imports/summary"),enabled:historical});
 const list=useQuery({queryKey:["imports",offset],queryFn:()=>api<Page<Batch>>("/imports?limit=20&offset="+offset),enabled:historical});
 const detail=useQuery({queryKey:["import",selected],queryFn:()=>api<Batch>("/imports/"+selected),enabled:historical&&!!selected});
 function reset(){setPreview(null);setResult(null);setConfirm(false);setError("")}
 async function send(mode:"validate"|"import"){
  if(!file||busy)return;
  setBusy(mode);setError("");
  try{
   const body=new FormData();body.append("file",file);body.append("source",source);
   if(mode==="validate"){setPreview(await api<Preview>("/imports/preview",{method:"POST",body}));setConfirm(false)}
   else{body.append("confirmed","true");const data=await api<Batch>("/imports",{method:"POST",body});setResult(data);setSelected(data.id);setPreview(null);setConfirm(false);setOffset(0);await Promise.all([qc.invalidateQueries({queryKey:["imports"]}),qc.invalidateQueries({queryKey:["import-summary"]}),qc.invalidateQueries({queryKey:["analytics"]}),qc.invalidateQueries({queryKey:["orders"]}),qc.invalidateQueries({queryKey:["customers"]})]);}
  }catch(e){setError((e as Error).message);if(mode==="validate")setPreview(null)}
  finally{setBusy(null)}
 }
 return <div className="import-page">
 <div className="page-intro"><div><h1>Data imports</h1><p>Validate historical order records and inspect their provenance.</p></div>{historical&&<button className="btn secondary" onClick={()=>{summary.refetch();list.refetch()}}><RefreshCw size={16}/> Refresh</button>}</div>
 {!historical?<section className="panel import-setup"><Database size={32}/><h2>Create a historical workspace</h2><p>Demo and historical records cannot be mixed. Run this command from your own ResolveAI project terminal, then sign out and use your new workspace credentials.</p><pre>docker compose exec api python -m app.imports.provision --slug historical --name "Historical Commerce" --email admin@history.test --currency BRL</pre><p>Choose a unique password when prompted. For a custom dataset, choose its currency instead of BRL. Historical workspaces cannot execute demo refunds.</p></section>:<>
 <section className="import-notice"><ShieldCheck size={21}/><div><strong>Historical workspace · {currency}</strong><p>Customer IDs are pseudonymized. Imported snapshots are not connected to live orders or payment systems.</p></div></section>
 {summary.error?<div className="ops-error" role="alert">{summary.error.message}</div>:summary.data?<><div className="ops-kpis import-kpis">{[{label:"Orders",value:summary.data.orders.toLocaleString(),Icon:Package},{label:"Customers",value:summary.data.customers.toLocaleString(),Icon:Users},{label:"Order value",value:money(summary.data.order_value_minor,currency),Icon:CreditCard},{label:"Recorded payments",value:money(summary.data.recorded_payments_minor,currency),Icon:Database},{label:"Recorded late shipments",value:summary.data.late_shipments.toLocaleString(),Icon:Truck}].map(({label,value,Icon})=><section className="panel import-kpi" key={label}><div><Icon size={17}/>{label}</div><strong>{value}</strong></section>)}</div><div className="import-range muted">{summary.data.first_order&&summary.data.last_order?<>Observed order dates: {date(summary.data.first_order)} – {date(summary.data.last_order)}. Totals are not recognized revenue.</>:"No historical orders imported yet."}</div></>:<div role="status" className="ops-empty">Loading historical totals…</div>}
 {canWrite&&<section className="panel"><div className="panel-head"><div><h2>Import a CSV batch</h2><p>Up to 5 MiB, 5,000 rows and 2,000 orders per file. Convert raw Olist files first.</p></div><FileSpreadsheet size={22}/></div>
 <div className="import-form">
 <label className="import-field">Data source<select aria-label="Data source" disabled={!!busy} value={source} onChange={e=>{setSource(e.target.value);reset()}}><option value="csv">Authorized normalized CSV</option>{currency==="BRL"&&<option value="olist">Converted Olist dataset</option>}</select></label>
 <label className="import-field">Normalized order CSV<input aria-label="Normalized order CSV" type="file" accept=".csv,text/csv" disabled={!!busy} onChange={e=>{reset();const f=e.target.files?.[0]||null;if(f&&f.size>SOURCE_LIMIT){setFile(null);setError("CSV exceeds 5 MiB.");e.target.value=""}else setFile(f)}}/></label>
 <p className="muted">Do not include customer names, email addresses, locations or credentials. Template: <code>datasets/import_templates/normalized_orders.csv</code>.</p>
 <div className="import-actions"><button className="btn secondary" disabled={!file||!!busy} onClick={()=>send("validate")}>{busy==="validate"?"Validating…":"Validate CSV"}</button><button className="btn primary" disabled={!preview?.valid||!confirm||!!busy} onClick={()=>send("import")}>{busy==="import"?"Importing…":"Commit import"}<ArrowRight size={16}/></button></div>
 {busy&&<div className="import-progress" role="status"><RefreshCw size={16} className="spin"/>{busy==="validate"?"Validating rows and checking existing records…":"Committing this batch in one database transaction…"}</div>}
 {error&&<div className="ops-error" role="alert">{error}</div>}
 {preview&&<div className="import-result"><strong>{preview.valid?<CheckCircle2 size={18}/>:<AlertCircle size={18}/>} {preview.valid?"Validation passed":"Validation rejected"} · {preview.row_count} rows</strong><ReportDetail r={preview}/>{preview.valid&&<label className="import-confirm"><input type="checkbox" checked={confirm} disabled={!!busy} onChange={e=>setConfirm(e.target.checked)}/>I confirm this historical dataset is authorized and ready to import.</label>}</div>}
 {result&&<div className="import-result" role="status"><strong>{result.state==="completed"?<CheckCircle2 size={18}/>:<AlertCircle size={18}/>} {result.replayed?"Existing batch replayed":pretty(result.state)}</strong><ReportDetail r={result}/>{result.state==="completed"&&<button className="btn secondary" onClick={onOrders}>View orders <ArrowRight size={16}/></button>}</div>}
 </div></section>}
 <section className="panel"><div className="panel-head"><div><h2>Import history</h2><p>Committed and rejected batches · duplicate uploads are safe to retry</p></div><span className="muted">{list.data?.total??0} batches</span></div>
 {list.isLoading?<div role="status" className="ops-empty">Loading history…</div>:list.error?<div className="ops-error" role="alert">{list.error.message}</div>:!list.data?.items.length?<div className="ops-empty">No imports yet.</div>:<><div className="table-scroll ops-table"><table><thead><tr>{["Source","Status","Rows","New orders","Skipped","Date","Details"].map(x=><th key={x} scope="col">{x}</th>)}</tr></thead><tbody>{list.data.items.map(b=><tr key={b.id} className={selected===b.id?"ops-row-selected":""}><td><strong>{b.source==="olist"?"Olist":"CSV"}</strong><small>{b.digest.slice(0,12)}</small></td><td><span className={"ops-state "+(b.state==="completed"?"ok":"wait")}>{pretty(b.state)}</span></td><td>{b.row_count}</td><td>{b.order_count}</td><td>{b.skipped_count}</td><td>{date(b.created_at)}</td><td><button className="btn secondary" aria-pressed={selected===b.id} onClick={()=>setSelected(b.id)}>Inspect</button></td></tr>)}</tbody></table></div><div className="ops-pager"><span>{offset+1}–{Math.min(offset+20,list.data.total)} of {list.data.total}</span><div><button className="btn secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-20))}>Previous</button><button className="btn secondary" disabled={offset+20>=list.data.total} onClick={()=>setOffset(offset+20)}>Next</button></div></div></>}
 {detail.isLoading&&selected&&<div role="status" className="ops-empty">Loading batch…</div>}{detail.error&&<div className="ops-error" role="alert">{detail.error.message}</div>}
 {detail.data&&<div className="import-form import-detail"><div className="import-actions"><h3>Batch details</h3><button className="btn secondary" onClick={()=>setSelected(null)}>Close</button></div><p className="muted">SHA-256: <code className="import-digest">{detail.data.digest}</code></p><ReportDetail r={detail.data}/></div>}
 </section>
 </>}
 </div>
}
