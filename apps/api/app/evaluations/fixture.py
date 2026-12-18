"""Deterministic HTTP substitute for infrastructure regression, never model quality."""
import hashlib
import json
import math
import re
import httpx
from app.rag.retrieval import tokenize

class FixtureModels:
    def __init__(self,model,embedding,dimension):
        self.model,self.embedding,self.dimension=model,embedding,dimension
    def handle(self,request):
        if request.url.path=="/api/tags":
            return httpx.Response(200,json={"models":[{"name":self.model},{"name":self.embedding}]})
        data=json.loads(request.content)
        if request.url.path=="/api/chat":
            msg=data["messages"][-1]["content"].casefold()
            # Independent lexical classifier, not a lookup of golden expected labels.
            intent="unsupported"
            if re.search(r"\b(policy|policies|manual|procedure|rules|warranty)\b",msg):intent="knowledge_policy"
            elif re.search(r"\b[a-z]+-\d{3,12}\b",msg):
                if re.search(r"\b(items|products|quantity)\b",msg):intent="order_items"
                elif re.search(r"\b(payment|paid)\b",msg):intent="payment_status"
                elif re.search(r"\b(shipment|tracking|delivery)\b",msg):intent="shipment_status"
                else:intent="order_summary"
            return httpx.Response(200,json={"message":{"content":json.dumps({"intent":intent})},"prompt_eval_count":len(tokenize(msg))+30,"eval_count":5})
        if request.url.path=="/api/embed":
            vectors=[]
            for text in data["input"]:
                v=[0.]*self.dimension
                for word in tokenize(text.split(": ",1)[-1]):
                    v[int(hashlib.sha256(word.encode()).hexdigest(),16)%self.dimension]+=1
                if not any(v):v[0]=1
                n=math.sqrt(sum(x*x for x in v));vectors.append([x/n for x in v])
            return httpx.Response(200,json={"embeddings":vectors})
        return httpx.Response(404)
