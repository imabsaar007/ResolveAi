from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
class ChunkSettings(BaseModel):
    model_config=ConfigDict(extra="forbid")
    chunk_size:int=Field(900,ge=200,le=1800)
    overlap:int=Field(120,ge=0,le=400)
    strategy:Literal["recursive","fixed","document"]="recursive"
    @model_validator(mode="after")
    def validate_overlap(self):
        if self.overlap>=self.chunk_size//2: raise ValueError("Overlap must be less than half the chunk size")
        return self

class SearchRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    query:str=Field(min_length=3,max_length=1000)
    top_k:int=Field(default=4,ge=1,le=8)
    mode:Literal["hybrid","dense","keyword"]="hybrid"
    document_id:str|None=Field(default=None,max_length=36)

class RAGFailure(Exception):
    def __init__(self,code:str,message:str):
        self.code,self.safe_message=code,message
        super().__init__(message)
