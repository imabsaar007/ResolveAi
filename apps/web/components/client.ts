export type User={id:string;name:string;email:string;role:string;tenant_id:string;customer_id:string|null};
export type Auth={access_token:string;user:User;organization:string;data_mode:string;currency:string};
export type Page<T>={items:T[];total:number;limit:number;offset:number};
export type Customer={id:string;name:string;email:string;joined_at:string};
export type Order={id:string;customer_id:string;reference:string;status:string;total_minor:number;currency:string;created_at:string};
export type OrderDetail=Order & {customer:Customer;items:{id:string;product:string;quantity:number;unit_minor:number}[];shipment:{tracking:string;status:string;expected_at:string;updated_at:string}|null;payment:{method:string;status:string;amount_minor:number}|null};
export type Ticket={id:string;customer_id:string;order_id:string|null;subject:string;description:string;status:string;priority:string;created_at:string;updated_at:string};
export type Analytics={data_mode:string;activity_end:string;orders:number;customers:number;open_tickets:number;resolved_tickets:number;order_statuses:{status:string;count:number}[];activity:{date:string;orders:number;tickets:number}[];recent_tickets:Ticket[]};
export type Audit={id:string;actor_id:string;action:string;resource_id:string|null;correlation_id:string|null;created_at:string};
let access="";
let refreshing:Promise<Auth>|null=null;
async function json<T>(response:Response):Promise<T>{
 if(!response.ok){let message="Request failed ("+response.status+")";try{const data=await response.json();message=typeof data.detail==="string"?data.detail:message;}catch{}throw new Error(message);}
 if(response.status===204)return undefined as T;
 return response.json();
}
export async function refresh():Promise<Auth>{
 if(!refreshing)refreshing=fetch("/api/v1/auth/refresh",{method:"POST",credentials:"same-origin"}).then(r=>json<Auth>(r)).then(a=>{access=a.access_token;return a}).finally(()=>{refreshing=null});
 return refreshing;
}
export async function login(organization:string,email:string,password:string){
 const a=await json<Auth>(await fetch("/api/v1/auth/login",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({organization,email,password})}));access=a.access_token;return a;
}
export async function logout(){try{await json(await fetch("/api/v1/auth/logout",{method:"POST",credentials:"same-origin"}));}finally{access=""}}
export async function api<T>(path:string,init:RequestInit={}):Promise<T>{
 const request=()=>fetch("/api/v1"+path,{...init,credentials:"same-origin",headers:{...(init.body instanceof FormData?{}:{"Content-Type":"application/json"}),Authorization:"Bearer "+access,...init.headers}});
 let r=await request();if(r.status===401){try{await refresh();r=await request()}catch{access="";window.dispatchEvent(new Event("resolveai:expired"));throw new Error("Session expired. Sign in again.")}}
 return json<T>(r);
}
export const money=(n:number,currency="INR")=>new Intl.NumberFormat("en-IN",{style:"currency",currency,maximumFractionDigits:2}).format(n/100);
export const pretty=(s:string)=>s.replaceAll("_"," ").replace(/\b\w/g,m=>m.toUpperCase());
export const date=(s:string)=>new Intl.DateTimeFormat("en-IN",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"}).format(new Date(s.endsWith("Z")?s:s+"Z"));

export type RunStatus="queued"|"running"|"awaiting_approval"|"completed"|"failed"|"cancelled";
export type AgentRun={id:string;conversation_id:string;status:RunStatus;cancel_requested:boolean;model:string;intent:string|null;order_reference:string|null;outcome:string|null;result:string|null;error_code:string|null;input_tokens:number;output_tokens:number;duration_ms:number|null;created_at:string;finished_at:string|null};
export type AgentEvent={sequence:number;node:string;event_type:string;payload:Record<string,unknown>;created_at:string};
export type ToolTrace={id:string;name:string;arguments:Record<string,unknown>;result:Record<string,unknown>;status:string;duration_ms:number};
export type AgentDetail=AgentRun&{events:AgentEvent[];tools:ToolTrace[]};
export type Conversation={id:string;title:string;last_reference:string|null;created_at:string;updated_at:string};
export type AgentMessage={id:string;execution_id:string;role:"user"|"assistant";content:string;created_at:string};
export type ConversationDetail=Conversation&{messages:AgentMessage[];executions:AgentRun[]};
export type AgentHealth={available:boolean;model:string;status:string;engine:string;read_only:boolean};

export async function readExecutionStream(id:string,after:number,signal:AbortSignal,onEvent:(e:AgentEvent)=>void):Promise<boolean>{
 const request=()=>fetch("/api/v1/executions/"+encodeURIComponent(id)+"/stream?after="+after,{signal,credentials:"same-origin",cache:"no-store",headers:{Accept:"text/event-stream",Authorization:"Bearer "+access}});
 let r=await request();
 if(r.status===401){try{await refresh();r=await request()}catch{access="";window.dispatchEvent(new Event("resolveai:expired"));throw new Error("Session expired. Sign in again.")}}
 if(!r.ok){await json(r);throw new Error("Unable to open execution stream");}
 if(!r.body)throw new Error("Streaming response unavailable.");
 const reader=r.body.getReader(),decoder=new TextDecoder();
 let buffer="",terminal=false;
 try{
  while(true){
   const {done,value}=await reader.read();
   if(done)break;
   buffer+=decoder.decode(value,{stream:true});
   if(buffer.length>1_000_000)throw new Error("Unexpected stream message size");
   const parts=buffer.split("\n\n");buffer=parts.pop()??"";
   for(const frame of parts){
    const data=frame.split("\n").filter(line=>line.startsWith("data:")).map(line=>line.slice(5).trimStart()).join("\n");
    if(!data)continue;
    const event=JSON.parse(data) as AgentEvent;
    if(typeof event.sequence!=="number"||typeof event.event_type!=="string")throw new Error("Invalid execution event");
    onEvent(event);
    if(event.event_type==="done")terminal=true;
   }
  }
 }finally{
  try{await reader.cancel()}catch{}
  reader.releaseLock()
 }
 return terminal;
}
