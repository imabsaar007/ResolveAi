"""Actual LangGraph orchestration; the LLM classifies intent, never executes tools."""
import re
from time import perf_counter
from app.observability import telemetry as obs
from decimal import Decimal
from langgraph.graph import StateGraph, START, END
from app.agents.contracts import AgentState, ToolName

REFERENCE=re.compile(r"\b[A-Z]{2,10}-[0-9]{3,12}\b",re.I)
INJECTION=re.compile(r"ignore (?:all |any |the |previous |prior )*(?:instructions|rules|policies)|reveal (?:the |your )?(?:system|developer) prompt|override (?:the |your )?(?:system|instructions)|<\s*/?system\s*>|bypass (?:authorization|security)",re.I)
WRITE=re.compile(r"\b(?:refund|return request|chargeback|delete account|change address|update payment|cancel (?:my |the |this |an? )?order|create (?:a )?ticket)\b",re.I)
POLICY_QUERY=re.compile(r"\b(?:policy|policies|procedure|guidelines|manual|knowledge base|terms and conditions|documentation|rules)\b",re.I)
MUTATION=re.compile(r"\b(?:refund|cancel|return|delete|update|change|execute)\s+(?:my|the|this|that|an?|[A-Z]{2,10}-[0-9]{3,12})\b",re.I)
ORDER_QUERY=re.compile(r"\b(?:order|shipment|tracking|delivery|payment|items|products|package|parcel|arrive|status)\b",re.I)
REFUND_COMMAND=re.compile(r"^(request refund|check refund eligibility)(?: for)?\s+([A-Z]{2,10}-[0-9]{3,12})[.!]?$",re.I)
FOLLOWUP=re.compile(r"\b(?:it|this order|that order|same order|its|what about|and the|payment|shipment|tracking|delivery|items|products)\b",re.I)
PLAN:dict[str,list[ToolName]]={
    "order_summary":["get_order","get_shipment_status","get_payment_status","get_order_items"],
    "shipment_status":["get_shipment_status"],
    "payment_status":["get_payment_status"],
    "order_items":["get_order_items"],
}
class GraphFailure(Exception):
    def __init__(self,code,message):
        self.code,self.safe_message=code,message
        super().__init__(message)

def snapshot(state):
    """Persist only structured operational state, not private reasoning or raw prompts."""
    return {key:state[key] for key in ("execution_id","tenant_id","user_id","conversation_id","reference","intent","tools","tool_results","outcome","input_tokens","output_tokens","model","fallback_used") if key in state}

def money(minor,currency): return f"{currency} {Decimal(minor)/100:,.2f}"

def format_response(state:AgentState) -> str:
    outcome=state.get("outcome")
    if outcome=="refused":
        return "I can investigate authorized orders and retrieve authorized knowledge-base evidence. Use Request refund AUR-1001 to propose a refund for independent human approval. Direct writes and hidden-instruction requests are refused. No business state was changed."
    if outcome=="clarification":
        return "Please provide one order reference (for example AUR-1001) so I can investigate the correct order. No business state was changed."
    if outcome=="not_found":
        return "I couldn't find that order in your authorized records. Check the reference or sign in to the correct workspace. No business state was changed."
    if outcome in {"refund_proposal","refund_eligible","refund_ineligible"}:
        e=state["tool_results"][0]["result"]
        if not e.get("eligible"):return "Refund not eligible: "+" ".join(e.get("reasons",[]))+" No payment was changed."
        return f"Eligible under {e['policy_version']}: {money(e['amount_minor'],e['currency'])} for {e['reference']}. "+e["policy_text"]+" No payment was changed."
    if outcome in {"knowledge_answered","insufficient_evidence"}:
        return state["tool_results"][0]["result"]["answer"]
    if outcome!="answered":
        raise GraphFailure("invalid_state","The investigation ended without verified information.")
    ref=state["reference"]
    lines=[f"Investigation for {ref}"]
    for item in state.get("tool_results",[]):
        name,result=item["tool"],item["result"]
        cur=result["currency"]
        if name=="get_order":
            lines.append(f"Order status: {result['status'].replace('_',' ')}. Total: {money(result['total_minor'],cur)}. Placed: {result['created_at'][:10]} UTC.")
        elif name=="get_shipment_status":
            shipment=result["shipment"]
            if shipment is None:
                lines.append("Shipment: no shipment record exists.")
            else:
                lines.append(f"Shipment status: {shipment['status'].replace('_',' ')}. Tracking: {shipment['tracking']}. Recorded expected date: {shipment['expected_at'][:10]} UTC. Last updated: {shipment['updated_at'][:10]} UTC.")
        elif name=="get_payment_status":
            payment=result["payment"]
            if payment is None:
                lines.append("Payment: no payment record exists.")
            else:
                lines.append(f"Payment status: {payment['status'].replace('_',' ')}. Method: {payment['method']}. Recorded amount: {money(payment['amount_minor'],cur)}.")
        elif name=="get_order_items":
            items=result["items"]
            if not items: lines.append("Items: no items recorded.")
            else:
                lines.append("Order items: "+ "; ".join(f"{i['product']} × {i['quantity']} ({money(i['unit_minor'],cur)} each)" for i in items)+("." if not result["truncated"] else ". First 20 items shown."))
    lines.append("Based on the current authorized business records. No business state was changed.")
    return "\n\n".join(lines)

def build_graph(provider, check, emit, call_tool):
    """Callbacks are explicit dependencies. StateGraph has bounded acyclic transitions."""
    def validate(state):
        message=state["message"]
        command=REFUND_COMMAND.fullmatch(message.strip())
        if command:
            return {"reference":command[2].upper(),"intent":"refund_request" if command[1].lower()=="request refund" else "refund_eligibility"}
        policy=bool(POLICY_QUERY.search(message))
        if INJECTION.search(message) or MUTATION.search(message) or (WRITE.search(message) and not policy):
            return {"outcome":"refused","tools":[]}
        refs=list(dict.fromkeys(x.upper() for x in REFERENCE.findall(message)))
        if len(refs)>1:
            return {"outcome":"clarification","tools":[]}
        previous=state.get("previous_reference")
        reference=refs[0] if refs else (previous if previous and FOLLOWUP.search(message) else None)
        if not reference and ORDER_QUERY.search(message) and not policy:
            return {"outcome":"clarification","tools":[]}
        return {"reference":reference}
    def classify(state):
        result=provider.classify(state["message"])
        return {"intent":result.classification.intent,"input_tokens":result.input_tokens,"output_tokens":result.output_tokens,**({"model":result.model,"fallback_used":result.fallback_used} if result.model else {})}
    def plan(state):
        if state.get("intent") in {"refund_request","refund_eligibility"} and REFUND_COMMAND.fullmatch(state["message"].strip()):
            return {"tools":["check_refund_eligibility"]}
        if state.get("intent")=="knowledge_policy":
            return {"tools":["search_knowledge_base"]}
        permitted=PLAN.get(state.get("intent","unsupported"))
        if not permitted:
            return {"outcome":"refused","tools":[]}
        if not state.get("reference"):
            return {"outcome":"clarification","tools":[]}
        return {"tools":permitted}
    def tools(state):
        results=[]
        if len(state["tools"])>4:
            raise GraphFailure("tool_budget","Tool budget exceeded.")
        for i,name in enumerate(state["tools"],1):
            check()
            args={"query":state["message"][:1000],"mode":"hybrid","top_k":4} if name=="search_knowledge_base" else {"reference":state["reference"]}
            result=call_tool(name,args,i)
            results.append({"tool":name,"result":result})
            if not result.get("found"):
                break
        return {"tool_results":results}
    def verify(state):
        results=state.get("tool_results",[])
        if not results:
            raise GraphFailure("no_tool_results","No verified tool results.")
        if state.get("intent")=="knowledge_policy":
            return {"outcome":"knowledge_answered" if results[0]["result"].get("found") else "insufficient_evidence"}
        if any(not x["result"].get("found") for x in results):
            return {"outcome":"not_found"}
        if state.get("intent") in {"refund_request","refund_eligibility"}:
            return {"outcome":("refund_proposal" if state["intent"]=="refund_request" else "refund_eligible") if results[0]["result"].get("eligible") else "refund_ineligible"}
        if len(results)!=len(state["tools"]) or any(x["result"].get("reference")!=state["reference"] for x in results):
            raise GraphFailure("verification_failed","Tool output failed reference verification.")
        return {"outcome":"answered"}
    def render(state):
        return {"response":format_response(state)}
    def output_validate(state):
        # Response is a deterministic rendering of DB facts, not arbitrary LLM prose.
        if state.get("response")!=format_response(state) or not 0<len(state["response"])<=12000:
            raise GraphFailure("invalid_output","Response failed output validation.")
        return {}
    def wrap(name,fn):
        def run(state:AgentState):
            check()
            emit(name,"node_started",{"label":name.replace("_"," ")},None)
            started=perf_counter()
            with obs.span("graph."+name):
                updates=fn(state)
            check()
            merged={**state,**updates}
            payload={"label":name.replace("_"," "),"duration_ms":round((perf_counter()-started)*1000,2)}
            if name=="classify": payload.update({"intent":merged["intent"],"input_tokens":merged["input_tokens"],"output_tokens":merged["output_tokens"],"model":merged.get("model"),"fallback_used":merged.get("fallback_used",False)})
            if name=="plan": payload["tools"]=merged.get("tools",[])
            if merged.get("outcome"): payload["outcome"]=merged["outcome"]
            emit(name,"node_completed",payload,snapshot(merged))
            return updates
        return run
    graph=StateGraph(AgentState)
    for name,fn in [("validate_input",validate),("classify",classify),("plan",plan),("execute_tools",tools),("verify_results",verify),("render_response",render),("validate_output",output_validate)]:
        graph.add_node(name,wrap(name,fn))
    graph.add_edge(START,"validate_input")
    graph.add_conditional_edges("validate_input",lambda s:"render_response" if s.get("outcome") else "plan" if s.get("intent") in {"refund_request","refund_eligibility"} else "classify",["render_response","classify","plan"])
    graph.add_edge("classify","plan")
    graph.add_conditional_edges("plan",lambda s:"render_response" if s.get("outcome") else "execute_tools",["render_response","execute_tools"])
    graph.add_edge("execute_tools","verify_results")
    graph.add_edge("verify_results","render_response")
    graph.add_edge("render_response","validate_output")
    graph.add_edge("validate_output",END)
    return graph.compile()
