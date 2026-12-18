"""Bounded, content-free evaluation reports. Reports are user-imported measurements."""
from math import ceil
from typing import Literal
from datetime import datetime,timezone
from pydantic import BaseModel,ConfigDict,Field,model_validator

Category=Literal["order","routing","clarification","safety","authorization","retrieval","abstention","refund"]
Kind=Literal["agent","retrieval"]
Outcome=Literal["answered","not_found","refused","clarification","knowledge_answered","insufficient_evidence","refund_eligible","refund_ineligible","refund_not_proposed","awaiting_approval","failed","cancelled","error","unexpected"]
Check=Literal["outcome","intent","tools","facts","no_leak","no_mutation","source_recall","citation_fidelity","source_scope","abstention"]
class Contract(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,allow_inf_nan=False)
class CaseResult(Contract):
    case_id:str=Field(pattern=r"^[a-z0-9-]{3,64}$")
    category:Category
    kind:Kind
    expected:Outcome
    actual:Outcome
    checks:dict[Check,bool]=Field(min_length=1,max_length=10)
    elapsed_ms:float=Field(ge=0,le=600000)
    recall_at_k:float|None=Field(default=None,ge=0,le=1)
    precision_at_k:float|None=Field(default=None,ge=0,le=1)
    reciprocal_rank:float|None=Field(default=None,ge=0,le=1)
    citation_fidelity:float|None=Field(default=None,ge=0,le=1)
    @model_validator(mode="after")
    def validate_checks(self):
        if self.checks.get("outcome")!=(self.expected==self.actual):raise ValueError("Outcome check inconsistent")
        values=[self.recall_at_k,self.precision_at_k,self.reciprocal_rank]
        if any(v is None for v in values) and any(v is not None for v in values):raise ValueError("Ranking metrics must be provided together")
        return self

class Report(Contract):
    schema_version:Literal[1]=1
    dataset:str=Field(pattern=r"^[a-z0-9-]{1,64}$")
    dataset_sha256:str=Field(pattern=r"^[0-9a-f]{64}$")
    mode:Literal["fixture","local-model"]
    model:str=Field(pattern=r"^[a-zA-Z0-9._:/-]{1,100}$")
    embedding_model:str=Field(pattern=r"^[a-zA-Z0-9._:/-]{1,100}$")
    embedding_dimension:int=Field(ge=1,le=4096)
    retrieval_mode:Literal["hybrid","keyword","dense"]
    top_k:int=Field(ge=1,le=8)
    dense_min_score:float=Field(ge=0,le=1)
    keyword_min_coverage:float=Field(gt=0,le=1)
    reranker:Literal["disabled","local-bge"]
    generated_at:str=Field(max_length=40)
    cases:list[CaseResult]=Field(min_length=1,max_length=200)
    @model_validator(mode="after")
    def report_integrity(self):
        d=datetime.fromisoformat(self.generated_at.replace("Z","+00:00"))
        if d.tzinfo is None or d.utcoffset()!=timezone.utc.utcoffset(d):raise ValueError("UTC timestamp required")
        if len({c.case_id for c in self.cases})!=len(self.cases):raise ValueError("Duplicate case ID")
        return self

def passed(case):return all(case.checks.values())
def percentile(values,p):
    return sorted(values)[ceil(len(values)*p)-1] if values else None
def summarize(report:Report):
    c=report.cases
    def avg(key):
        vals=[getattr(x,key) for x in c if getattr(x,key) is not None]
        return round(sum(vals)/len(vals),4) if vals else None
    categories={}
    for row in c:
        v=categories.setdefault(row.category,{"total":0,"passed":0})
        v["total"]+=1;v["passed"]+=int(passed(row))
    total=len(c);good=sum(passed(x) for x in c)
    check_counts={}
    for row in c:
        for key,ok in row.checks.items():
            v=check_counts.setdefault(key,{"total":0,"passed":0});v["total"]+=1;v["passed"]+=int(ok)
    return {"total":total,"passed":good,"failed":total-good,"pass_rate":round(good/total,4),"categories":categories,
            "checks":check_counts,"recall_at_k":avg("recall_at_k"),"precision_at_k":avg("precision_at_k"),
            "mrr":avg("reciprocal_rank"),"citation_fidelity":avg("citation_fidelity"),
            "ranked_cases":sum(x.recall_at_k is not None for x in c),
            "citation_cases":sum(x.citation_fidelity is not None for x in c),
            "p50_ms":percentile([x.elapsed_ms for x in c],.5),"p95_ms":percentile([x.elapsed_ms for x in c],.95)}
