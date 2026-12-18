from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
class Decision(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True,strict=True)
    decision:Literal["approve","reject","clarification"]
    digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    note:str=Field(default="",max_length=500)
    @model_validator(mode="after")
    def require_reason(self):
        if self.decision!="approve" and not self.note:raise ValueError("A reason is required")
        return self
class ExecuteArgs(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    approval_id:str=Field(pattern=r"^[a-f0-9-]{36}$")
    digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    note:str=Field(default="",max_length=500)
