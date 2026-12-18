from typing import Literal, TypedDict, Any
from pydantic import BaseModel, ConfigDict, Field, field_validator

Intent = Literal["order_summary","shipment_status","payment_status","order_items","knowledge_policy","refund_request","refund_eligibility","unsupported"]
ToolName = Literal["get_order","get_shipment_status","get_payment_status","get_order_items","search_knowledge_base","check_refund_eligibility"]
RunStatus = Literal["queued","running","awaiting_approval","completed","failed","cancelled"]

class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Literal["order_summary","shipment_status","payment_status","order_items","knowledge_policy","unsupported"]

class ClassifiedResult(BaseModel):
    classification: Classification
    model: str | None = None
    fallback_used: bool = False
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reference: str = Field(pattern=r"^[A-Z]{2,10}-[0-9]{3,12}$", max_length=32)

class ExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=2000)
    @field_validator("message")
    @classmethod
    def safe_text(cls, value: str):
        if any(ord(c)<32 and c not in "\n\r\t" for c in value):
            raise ValueError("Control characters are not accepted")
        return value

class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(default="New investigation", min_length=1, max_length=100)

class AgentState(TypedDict, total=False):
    execution_id: str
    model: str
    fallback_used: bool
    tenant_id: str
    user_id: str
    conversation_id: str
    message: str
    previous_reference: str | None
    reference: str | None
    intent: Intent
    tools: list[ToolName]
    tool_results: list[dict[str, Any]]
    outcome: str
    response: str
    input_tokens: int
    output_tokens: int
