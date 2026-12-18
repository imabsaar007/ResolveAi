"""TEST ONLY: deterministic Ollama-shaped HTTP server for local E2E validation.

Never run this as a production provider. The actual app defaults to real Ollama.
"""
from fastapi import FastAPI
import json,hashlib,math
from app.rag.retrieval import tokenize
app=FastAPI(title="TEST ONLY: Ollama contract fixture")

@app.get("/api/tags")
def tags():
    return {"models":[{"name":"qwen2.5:1.5b"},{"name":"nomic-embed-text"}]}

@app.post("/api/chat")
def chat(data:dict):
    text=data["messages"][-1]["content"].lower()
    intent="knowledge_policy" if "policy" in text or "eligibility" in text else "payment_status" if "payment" in text else "shipment_status" if "tracking" in text or "shipment" in text else "order_items" if "items" in text else "order_summary"
    return {"message":{"role":"assistant","content":json.dumps({"intent":intent})},"prompt_eval_count":71,"eval_count":8}

@app.post("/api/embed")
def embed(data:dict):
    vectors=[]
    for text in data["input"]:
        vector=[0.0]*128
        for word in tokenize(text.split(": ",1)[-1]):
            vector[int(hashlib.sha256(word.encode()).hexdigest(),16)%128]+=1
        if not any(vector):vector[0]=1
        norm=math.sqrt(sum(x*x for x in vector))
        vectors.append([x/norm for x in vector])
    return {"embeddings":vectors}
