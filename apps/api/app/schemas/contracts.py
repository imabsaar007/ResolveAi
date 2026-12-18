from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

class Login(BaseModel):
    model_config=ConfigDict(extra="forbid")
    organization: str=Field(min_length=1,max_length=64)
    email: str=Field(min_length=3,max_length=254)
    password: str=Field(min_length=1,max_length=128)

class TicketCreate(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    customer_id: str=Field(min_length=1,max_length=36)
    order_id: str|None=None
    subject: str=Field(min_length=4,max_length=160)
    description: str=Field(min_length=5,max_length=4000)
    priority: Literal["low","normal","high"]="normal"

class TicketUpdate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    status: Literal["open","in_progress","escalated","resolved"]

class UserOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id: str
    name: str
    email: str
    role: str
    tenant_id: str
    customer_id: str|None

class AuthOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"]="bearer"
    user: UserOut
    organization: str
    data_mode: str="demo"
    currency: str="INR"
