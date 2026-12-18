"use client";
import {useState,useEffect,useRef,FormEvent} from "react";
import {useQuery,useQueryClient} from "@tanstack/react-query";
import {Bot,Plus,Send,Square,Activity,MessageSquare,ChevronRight,CheckCircle2,AlertCircle,Clock3,ShieldCheck,RefreshCw,Wrench,Terminal,Package,Truck,CreditCard,FileText,Copy,Check,PanelRight,ArrowUpRight} from "lucide-react";
import {api,AgentRun,AgentEvent,AgentDetail,Conversation,ConversationDetail,AgentHealth,Page,readExecutionStream,pretty,date} from "./client";

const TERMINAL=new Set(["completed","failed","cancelled"]);
const prompts=[
 {label:"Investigate an order",template:"Investigate order ",Icon:Package},
 {label:"Check shipment",template:"Track shipment ",Icon:Truck},
 {label:"Check payment",template:"Check payment status for ",Icon:CreditCard},
 {label:"Review order items",template:"Show order items for ",Icon:FileText},
 {label:"Request a refund",template:"Request refund AUR-1001",Icon:CreditCard},
 {label:"Ask about a policy",template:"What is the refund policy?",Icon:FileText},
];
const labels:Record<string,string>={validate_input:"Validate input",classify:"Classify intent",plan:"Select authorized tools",execute_tools:"Execute tools",verify_results:"Verify results",render_response:"Ground response",validate_output:"Validate output"};
const toolLabels:Record<string,string>={get_order:"Order record",get_shipment_status:"Shipment record",get_payment_status:"Payment record",get_order_items:"Order items",search_knowledge_base:"Knowledge evidence",check_refund_eligibility:"Refund eligibility",propose_refund:"Exact-action proposal",execute_refund:"Simulated refund receipt"};
function statusLabel(s:string){return pretty(s)}
function RunBadge({status}:{status:string}){const Icon=status==="completed"?CheckCircle2:status==="failed"||status==="cancelled"?AlertCircle:status==="running"?Activity:Clock3;return <span className={"agent-badge "+status}><Icon size={13}/>{statusLabel(status)}</span>}
function ErrorCallout({message,onRetry}:{message:string;onRetry?:()=>void}){return <div className="agent-alert" role="alert"><AlertCircle size={17}/><div>{message}</div>{onRetry&&<button className="btn ghost" onClick={onRetry}>Retry</button>}</div>}
function CodeData({data}:{data:unknown}){return <pre className="agent-json">{JSON.stringify(data,null,2)}</pre>}
function Trace({run,events,tools,onRefresh,loading}:{run:AgentRun|undefined;events:AgentEvent[];tools:AgentDetail["tools"];onRefresh:()=>void;loading:boolean}){
 const nodes=events.filter(e=>e.event_type==="node_started"||e.event_type==="node_completed");
 const names=[...new Set(nodes.map(e=>e.node))];
 const liveTools=events.filter(e=>e.event_type==="tool").map(e=>({id:String(e.sequence),name:String(e.payload.name),arguments:e.payload.arguments,result:e.payload.result,status:String(e.payload.status),duration_ms:Number(e.payload.duration_ms)}));
 const displayed=tools.length?tools:liveTools;
 return <section className="agent-trace panel" aria-label="Execution inspector"><div className="agent-panel-head"><div className="agent-section-title"><PanelRight size={17}/><h2>Execution inspector</h2></div><button className="iconbtn" aria-label="Refresh execution trace" onClick={onRefresh} disabled={!run||loading}><RefreshCw size={16} className={loading?"spin":""}/></button></div>{!run?<div className="trace-empty"><Activity size={27}/><h3>No execution selected</h3><p>Run an investigation to see its graph and tool results.</p></div>:<div className="trace-inner"><div className="trace-summary"><RunBadge status={run.status}/><span className="mono" title={run.id}>{run.id.slice(0,8)}</span></div><div className="trace-facts"><div><span>Intent</span><b>{run.intent?pretty(run.intent):"—"}</b></div><div><span>Duration</span><b>{run.duration_ms==null?"—":(run.duration_ms/1000).toFixed(2)+" s"}</b></div><div><span>Input / output tokens</span><b>{run.input_tokens} / {run.output_tokens}</b></div><div><span>Tools</span><b>{displayed.length}</b></div><div><span>Model</span><b>{run.model}</b></div></div>{run.error_code&&<div className="trace-error"><AlertCircle size={15}/>{pretty(run.error_code)}</div>}{events.filter(e=>e.event_type==="retry").map(e=><div key={e.sequence} className="trace-error"><RefreshCw size={15}/> Attempt {String(e.payload.attempt)} retry: {pretty(String(e.payload.error_code))}</div>)}<div className="trace-subheading">GRAPH TIMELINE</div>{names.length?<ol className="trace-timeline">{names.map(name=>{const done=nodes.some(e=>e.node===name&&e.event_type==="node_completed");return <li key={name}><span className={"node-indicator "+(done?"done":"running")}>{done?<Check size={13}/>:<Activity size={13}/>}</span><div><strong>{labels[name]||pretty(name)}</strong><small>{done?"Completed":TERMINAL.has(run.status)?"Interrupted":"Running"}</small></div></li>})}</ol>:<p className="trace-muted">Waiting for graph events.</p>}<div className="trace-subheading">TOOL RESULTS</div>{displayed.length?displayed.map(t=><details className="trace-tool" key={t.id}><summary><Wrench size={15}/><span>{toolLabels[t.name]||t.name}<small>{t.name} · {t.duration_ms} ms</small></span><span className={"tool-dot "+t.status}/><ChevronRight size={15}/></summary><div className="trace-tool-data"><div className="trace-subheading">ARGUMENTS</div><CodeData data={t.arguments}/><div className="trace-subheading">RESULT</div><CodeData data={t.result}/></div></details>):<p className="trace-muted">No tools invoked.</p>}<div className="trace-foot"><ShieldCheck size={15}/> Authorized MCP tools · independent approval</div></div>}</section>
}
export default function AgentPlayground({initialConversation,initialExecution,historical=false}:{initialConversation?:string;initialExecution?:string;historical?:boolean}={}){
 const qc=useQueryClient();
 const [selected,setSelected]=useState<string|null>(initialConversation??null),[traceId,setTraceId]=useState<string|null>(initialExecution??null),[draft,setDraft]=useState(""),[sending,setSending]=useState(false),[error,setError]=useState(""),[streamTarget,setStreamTarget]=useState<AgentRun|null>(null),[events,setEvents]=useState<AgentEvent[]>([]),[partial,setPartial]=useState(""),[streamError,setStreamError]=useState(""),[streamDone,setStreamDone]=useState(false),[reconnect,setReconnect]=useState(0),[canceling,setCanceling]=useState(false),[copied,setCopied]=useState(false);
 const boxRef=useRef<HTMLTextAreaElement>(null), endRef=useRef<HTMLDivElement>(null);
 const conversations=useQuery({queryKey:["agent-conversations"],queryFn:()=>api<Page<Conversation>>("/conversations")});
 const history=useQuery({queryKey:["agent-conversation",selected],queryFn:()=>api<ConversationDetail>("/conversations/"+selected),enabled:!!selected,refetchInterval:q=>q.state.data?.executions.at(-1)?.status==="awaiting_approval"?2000:false});
 const health=useQuery({queryKey:["agent-health"],queryFn:()=>api<AgentHealth>("/agent/health"),refetchInterval:45000,retry:false});
 const trace=useQuery({queryKey:["agent-trace",traceId],queryFn:()=>api<AgentDetail>("/executions/"+traceId),enabled:!!traceId,refetchInterval:q=>q.state.data?.status==="awaiting_approval"?2000:false});
 const recent=history.data?.executions.at(-1);
 const waiting=recent?.status==="awaiting_approval"||(events.some(e=>e.event_type==="paused")&&recent?.status!=="completed"&&recent?.status!=="cancelled"&&recent?.status!=="failed");
 const running=waiting||(streamTarget&&!streamDone)||(!streamTarget&&recent&&!TERMINAL.has(recent.status));
 const chosenTrace=trace.data??(streamTarget?.id===traceId?streamTarget:history.data?.executions.find(r=>r.id===traceId));
 const traceEvents=(streamTarget?.id===traceId&&events.length&&!streamDone)?events:(trace.data?.events??events);
 const liveRun=chosenTrace&&streamTarget?.id===traceId&&!streamDone?{...chosenTrace,status:events.some(e=>e.event_type==="running")?"running" as const:chosenTrace.status,intent:String(events.find(e=>e.node==="classify"&&e.event_type==="node_completed")?.payload.intent||chosenTrace.intent||"")||null,input_tokens:Number(events.find(e=>e.node==="classify"&&e.event_type==="node_completed")?.payload.input_tokens??chosenTrace.input_tokens),output_tokens:Number(events.find(e=>e.node==="classify"&&e.event_type==="node_completed")?.payload.output_tokens??chosenTrace.output_tokens)}:chosenTrace;

 function open(id:string|null){
  setSelected(id);setTraceId(null);setStreamTarget(null);setStreamDone(false);setEvents([]);setPartial("");setStreamError("");setError("");
 }
 useEffect(()=>{
  if(!selected&&!streamTarget&&conversations.data?.items.length){setSelected(conversations.data.items[0].id)}
 },[conversations.data,selected,streamTarget]);
 useEffect(()=>{
  if(recent&&!traceId)setTraceId(recent.id);
  if(recent&&!TERMINAL.has(recent.status)&&!streamTarget){setStreamTarget(recent);if(!traceId)setTraceId(recent.id)}
 },[recent,traceId,streamTarget]);
 useEffect(()=>{
  if(!streamTarget)return;
  const controller=new AbortController(),target=streamTarget;
  let cursor=0,finished=false;
  setEvents([]);setPartial("");setStreamDone(false);setStreamError("");
  const onEvent=(event:AgentEvent)=>{
   if(controller.signal.aborted||event.sequence<=cursor)return;
   cursor=event.sequence;
   setEvents(old=>[...old,event]);
   if(event.event_type==="retry"||event.event_type==="retry_started")setPartial("");
   if(event.event_type==="delta")setPartial(old=>old+String(event.payload.text??""));
   if(event.event_type==="done"||event.event_type==="paused"){
    finished=true;setStreamDone(true);
    if(typeof event.payload.result==="string")setPartial(event.payload.result);
    qc.invalidateQueries({queryKey:["agent-conversation",target.conversation_id]});
    qc.invalidateQueries({queryKey:["agent-conversations"]});
    qc.invalidateQueries({queryKey:["agent-trace",target.id]});
   }
  };
  async function connect(){
   for(let i=0;i<3&&!controller.signal.aborted&&!finished;i++){
    try{await readExecutionStream(target.id,cursor,controller.signal,onEvent)}catch(e){if(controller.signal.aborted)return;if(i===2){setStreamError((e as Error).message);return;}}
    if(finished||controller.signal.aborted)return;
    await new Promise(r=>setTimeout(r,350*(i+1)));
   }
   if(!controller.signal.aborted&&!finished)setStreamError("Stream disconnected. The execution may still be running. Reconnect to recover its events.");
  }
  connect();
  return ()=>controller.abort();
 },[streamTarget,reconnect,qc]);
 useEffect(()=>{if(recent?.id===traceId&&TERMINAL.has(recent.status))qc.invalidateQueries({queryKey:["agent-trace",traceId]})},[recent?.status,recent?.id,traceId,qc]);
 useEffect(()=>{const node=endRef.current?.parentElement;if(node)node.scrollTop=node.scrollHeight},[partial,history.data?.messages.length]);
 async function create(){
  setSending(true);setError("");
  try{const c=await api<Conversation>("/conversations",{method:"POST",body:JSON.stringify({})});open(c.id);await qc.invalidateQueries({queryKey:["agent-conversations"]});boxRef.current?.focus()}
  catch(e){setError((e as Error).message)}finally{setSending(false)}
 }
 async function send(e:FormEvent){
  e.preventDefault();const message=draft.trim();if(!message||sending||running)return;
  setSending(true);setError("");setStreamError("");
  try{
   let cid=selected;
   if(!cid){const c=await api<Conversation>("/conversations",{method:"POST",body:JSON.stringify({})});cid=c.id;setSelected(cid)}
   const run=await api<AgentRun>("/conversations/"+cid+"/executions",{method:"POST",body:JSON.stringify({message})});
   setDraft("");setStreamDone(false);setPartial("");setEvents([]);setTraceId(run.id);setStreamTarget(run);
   await qc.invalidateQueries({queryKey:["agent-conversations"]});
   await qc.invalidateQueries({queryKey:["agent-conversation",cid]});
  }catch(e){setError((e as Error).message)}finally{setSending(false)}
 }
 async function cancel(){
  const id=streamTarget?.id??recent?.id;if(!id)return;
  setCanceling(true);setError("");
  try{await api("/executions/"+id+"/cancel",{method:"POST"});await qc.invalidateQueries({queryKey:["agent-trace",id]});await qc.invalidateQueries({queryKey:["agent-conversation",selected]});await qc.invalidateQueries({queryKey:["approvals"]})}
  catch(e){setError((e as Error).message)}finally{setCanceling(false)}
 }
 const messages=history.data?.messages??[];
 const persistedAssistant=streamTarget&&messages.some(m=>m.execution_id===streamTarget.id&&m.role==="assistant");
 return <><div className="page-intro"><div><h1>Agent playground</h1><p>Investigate orders, retrieve policy evidence and propose simulated refunds for human approval.</p></div><div className="agent-model-status"><span className={health.data?.available?"live-dot":"offline-dot"}/><div><strong>{health.isLoading?"Checking local model":health.data?.available?"Ollama ready":health.isError?"Model status unavailable":pretty(health.data?.status??"unavailable")}</strong><small>{health.data?.model??"Local Ollama"}</small></div><button className="iconbtn" onClick={()=>health.refetch()} aria-label="Check local model"><RefreshCw size={15} className={health.isFetching?"spin":""}/></button></div></div>
 {health.data&&!health.data.available&&<div className="agent-model-warning" role="status"><AlertCircle size={18}/><div><strong>Local model not ready</strong><p>Start Ollama and install <code>{health.data.model}</code>. The agent will return a real provider error if inference is unavailable.</p></div></div>}
 <div className="agent-layout"><section className="agent-conversations panel"><div className="agent-panel-head"><div className="agent-section-title"><MessageSquare size={17}/><h2>Conversations</h2></div><button className="iconbtn" aria-label="New conversation" disabled={sending} onClick={create}><Plus size={19}/></button></div><div className="conversation-list">{conversations.isLoading?<p className="trace-muted">Loading…</p>:conversations.error?<ErrorCallout message={conversations.error.message} onRetry={()=>conversations.refetch()}/>:conversations.data?.items.length?conversations.data.items.map(c=><button key={c.id} className={"conversation-row "+(selected===c.id?"selected":"")} disabled={sending} onClick={()=>{if(c.id!==selected)open(c.id)}}><MessageSquare size={16}/><span><b>{c.last_reference??c.title}</b><small>{date(c.updated_at)}</small></span>{selected===c.id&&<ChevronRight size={15}/>}</button>):<p className="trace-muted">No investigations yet.</p>}</div><button className="btn secondary new-conversation" disabled={sending} onClick={create}><Plus size={16}/> New conversation</button></section>
 <section className="agent-chat panel" aria-label="Conversation"><div className="agent-panel-head"><div className="agent-section-title"><Bot size={19}/><div><h2>{history.data?.last_reference?history.data.last_reference+" investigation":"Order investigator"}</h2><small>LangGraph · MCP tools</small></div></div><span className="read-only-pill"><ShieldCheck size={14}/> Approval gated</span></div><div className="agent-messages">
 {history.isLoading&&selected?<div className="trace-empty"><Activity size={24}/><p>Loading conversation…</p></div>:history.error?<ErrorCallout message={history.error.message} onRetry={()=>history.refetch()}/>:!messages.length&&!streamTarget?<div className="agent-empty"><div className="agent-emblem"><Bot size={32} strokeWidth={1.8}/></div><h2>What would you like to investigate?</h2><p>{historical?"Enter an authorized historical order reference or ask a policy question. Historical refund execution is disabled.":"Enter an authorized order reference or ask a policy question. Refund requests pause until an independent manager or administrator approves."}</p><div className="agent-suggestions">{prompts.filter(p=>!historical||p.label!=="Request a refund").map(({label,template,Icon})=><button key={label} onClick={()=>{setDraft(template);boxRef.current?.focus()}}><Icon size={19}/><span>{label}</span><ArrowUpRight size={15}/></button>)}</div></div>:<>{messages.map(m=><div key={m.id} className={"chat-row "+m.role}><div className="message-avatar">{m.role==="assistant"?<Bot size={18}/>:"You"}</div><div className="chat-content"><div className="message-label">{m.role==="assistant"?"ResolveAI":"You"}{m.role==="assistant"&&<button className="trace-link" onClick={()=>setTraceId(m.execution_id)}>View trace <ChevronRight size={13}/></button>}</div><div className="message-body">{m.content}</div>{m.role==="assistant"&&["answered","knowledge_answered"].includes(history.data?.executions.find(r=>r.id===m.execution_id)?.outcome??"")&&<span className="message-foot"><ShieldCheck size={13}/> Verified workflow result</span>}</div></div>)}{streamTarget&&!persistedAssistant&&<div className="chat-row assistant"><div className="message-avatar"><Bot size={18}/></div><div className="chat-content"><div className="message-label">ResolveAI <span className="agent-badge running"><Activity size={13}/>{waiting?"Awaiting approval":streamDone?"Finished":"Investigating"}</span></div><div className="message-body" aria-live="polite">{partial||recent?.result||"Checking the request and authorized records…"}</div></div></div>}</>}
 {waiting&&<div className="agent-model-warning"><Clock3 size={18}/><div><strong>Waiting for independent approval</strong><p>No refund has executed. Review the proposal in the approval inbox.</p><button className="btn secondary" onClick={()=>{window.location.hash="approvals"}}>Open approval inbox <ArrowUpRight size={15}/></button></div></div>}<div ref={endRef}/></div>
 <div className="agent-composer">{error&&<ErrorCallout message={error}/>} {streamError&&<ErrorCallout message={streamError} onRetry={()=>setReconnect(n=>n+1)}/>}<form onSubmit={send}><textarea ref={boxRef} aria-label="Message to order investigator" placeholder={historical?"Investigate a HIST order reference":"Investigate AUR-1001 or request a refund"} rows={3} required maxLength={2000} value={draft} disabled={sending||!!running} onChange={e=>setDraft(e.target.value)}/><div className="agent-composer-actions"><span>{draft.length}/2000 characters</span>{running?<button type="button" className="btn secondary" disabled={canceling} onClick={cancel}><Square size={14}/>{canceling?"Cancelling…":"Cancel run"}</button>:<button className="btn primary" disabled={sending||!draft.trim()}><Send size={16}/>{sending?"Starting…":"Send message"}</button>}</div></form><p>Local model classification · Grounded tool-backed response · No external APIs</p></div></section>
 <div className="agent-inspector-col">{history.data?.executions.length? <div className="trace-select panel"><label htmlFor="trace-run">Inspect execution</label><select id="trace-run" value={traceId??""} onChange={e=>setTraceId(e.target.value)}>{[...history.data.executions].reverse().map(r=><option key={r.id} value={r.id}>{(r.order_reference??"Investigation")+" · "+statusLabel(r.status)+" · "+r.id.slice(0,6)}</option>)}</select></div>:null}{trace.error&&<ErrorCallout message={trace.error.message} onRetry={()=>trace.refetch()}/>}<Trace run={liveRun} events={traceEvents} tools={trace.data?.tools??[]} loading={trace.isFetching} onRefresh={()=>trace.refetch()}/>{chosenTrace&&<div className="trace-id panel"><span>Execution ID</span><div><code>{chosenTrace.id}</code><button className="iconbtn" aria-label="Copy execution ID" onClick={async()=>{try{await navigator.clipboard.writeText(chosenTrace.id);setCopied(true);setTimeout(()=>setCopied(false),1000)}catch{setCopied(false)}}}>{copied?<Check size={15}/>:<Copy size={15}/>}</button></div></div>}</div></div></>
}
