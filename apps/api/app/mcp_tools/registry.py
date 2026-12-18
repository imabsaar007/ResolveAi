"""MCP tool contracts. Only server-side contexts grant access to writes."""
from typing import Any
from dataclasses import dataclass
from pydantic import BaseModel,ConfigDict
from app.agents.contracts import OrderArgs
from app.approvals.contracts import ExecuteArgs
from app.rag.contracts import SearchRequest
from app.agents.tools import TOOL_REGISTRY
from app.approvals.policy import REQUESTERS,REVIEWERS
ALL_ROLES={"admin","manager","operator","auditor","customer"}
class Result(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    found:bool
    error:str|None=None
    http_status:int|None=None
class OrderResult(Result):
    reference:str|None=None
    currency:str|None=None
    status:str|None=None
    total_minor:int|None=None
    created_at:str|None=None
class ShipmentResult(Result):
    reference:str|None=None
    currency:str|None=None
    shipment:dict[str,Any]|None=None
class PaymentResult(Result):
    reference:str|None=None
    currency:str|None=None
    payment:dict[str,Any]|None=None
class ItemsResult(Result):
    reference:str|None=None
    currency:str|None=None
    items:list[dict[str,Any]]|None=None
    truncated:bool|None=None
class CustomerResult(Result):
    reference:str|None=None
    customer:dict[str,Any]|None=None
class KnowledgeResult(Result):
    query:str|None=None
    mode:str|None=None
    status:str|None=None
    answer:str|None=None
    results:list[dict[str,Any]]|None=None
    reranker:str|None=None
class EligibilityResult(Result):
    eligible:bool|None=None
    reasons:list[str]|None=None
    reference:str|None=None
    order_id:str|None=None
    customer_id:str|None=None
    customer:str|None=None
    amount_minor:int|None=None
    currency:str|None=None
    order_status:str|None=None
    payment_id:str|None=None
    payment_status:str|None=None
    shipment_status:str|None=None
    shipment_id:str|None=None
    expected_at:str|None=None
    shipment_updated_at:str|None=None
    policy_version:str|None=None
    policy_text:str|None=None
class ProposalResult(Result):
    reason:str|None=None
    approval_id:str|None=None
    status:str|None=None
    digest:str|None=None
    amount_minor:int|None=None
    currency:str|None=None
    expires_at:str|None=None
class DecisionResult(Result):
    approval:dict[str,Any]|None=None
@dataclass(frozen=True)
class ToolSpec:
    description:str
    input:type[BaseModel]
    output:type[BaseModel]
    roles:set[str]
    risk:str="read_only"
    approval:bool=False
    timeout:int=60
    idempotency:str="Read-only; no business mutation."
    context:str="read"
    def public(self,name):
        return {"name":name,"description":self.description,"input_schema":self.input.model_json_schema(),"output_schema":self.output.model_json_schema(),"roles":sorted(self.roles),"risk":self.risk,"requires_approval":self.approval,"timeout_seconds":self.timeout,"retry_policy":"No automatic retry in Phase 4; retry read calls manually." if self.context=="read" else "No automatic retry; use the existing execution or approval ID.","idempotency":self.idempotency,"context":self.context}
REGISTRY={
    "get_order":ToolSpec(TOOL_REGISTRY["get_order"],OrderArgs,OrderResult,ALL_ROLES),
    "get_shipment_status":ToolSpec(TOOL_REGISTRY["get_shipment_status"],OrderArgs,ShipmentResult,ALL_ROLES),
    "get_payment_status":ToolSpec(TOOL_REGISTRY["get_payment_status"],OrderArgs,PaymentResult,ALL_ROLES),
    "get_order_items":ToolSpec(TOOL_REGISTRY["get_order_items"],OrderArgs,ItemsResult,ALL_ROLES),
    "get_customer":ToolSpec("Read the minimum customer identity associated with a scoped order.",OrderArgs,CustomerResult,ALL_ROLES),
    "search_knowledge_base":ToolSpec(TOOL_REGISTRY["search_knowledge_base"],SearchRequest,KnowledgeResult,ALL_ROLES,timeout=90),
    "check_refund_eligibility":ToolSpec("Evaluate deterministic delayed-order refund policy.",OrderArgs,EligibilityResult,ALL_ROLES),
    "propose_refund":ToolSpec("Persist exact reviewed action and pause its authenticated agent execution; no refund yet.",OrderArgs,ProposalResult,REQUESTERS,"proposal",True,60,"Unique execution and one pending proposal per order.","agent"),
    "execute_refund":ToolSpec("Execute approved full simulated refund; requires the independently authenticated reviewer and matching digest.",ExecuteArgs,DecisionResult,REVIEWERS,"high",True,60,"Unique approval and order refund ledger; replay returns receipt.","human"),
}
