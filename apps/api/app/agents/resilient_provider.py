"""Optional fallback to another locally installed model, never a fake answer."""
from threading import Lock
from time import monotonic
from app.agents.provider import OllamaProvider,ProviderFailure
class CircuitBreaker:
    def __init__(self,threshold,cooldown,clock=monotonic):
        self.threshold,self.cooldown,self.clock=threshold,cooldown,clock
        self.failures=0;self.open_until=0.;self.probe=False;self.lock=Lock()
    def allow(self):
        with self.lock:
            if self.open_until:
                if self.clock()<self.open_until or self.probe:return False
                self.probe=True
            return True
    def success(self):
        with self.lock:self.failures=0;self.open_until=0.;self.probe=False
    def failure(self):
        with self.lock:
            self.failures+=1;self.probe=False
            if self.failures>=self.threshold:self.open_until=self.clock()+self.cooldown
    def status(self):
        with self.lock:return "open" if self.open_until>self.clock() else "half_open" if self.open_until else "closed"

class ResilientProvider:
    def __init__(self,settings,primary=None,fallback=None,clock=monotonic):
        timeout=min(settings.ollama_timeout_seconds,max(.1,(settings.agent_timeout_seconds-5)/2)) if settings.fallback_model else settings.ollama_timeout_seconds
        self.providers=[(settings.ollama_model,primary or OllamaProvider(settings.ollama_url,settings.ollama_model,timeout))]
        if settings.fallback_model:self.providers.append((settings.fallback_model,fallback or OllamaProvider(settings.ollama_url,settings.fallback_model,timeout)))
        self.breakers={name:CircuitBreaker(settings.breaker_failures,settings.breaker_cooldown_seconds,clock) for name,_ in self.providers}
    def classify(self,message):
        last=None
        for index,(name,p) in enumerate(self.providers):
            breaker=self.breakers[name]
            if not breaker.allow():continue
            try:
                result=p.classify(message)
                breaker.success()
                return result.model_copy(update={"model":name,"fallback_used":index>0})
            except ProviderFailure as exc:
                breaker.failure();last=exc
        if last:raise last
        raise ProviderFailure("model_circuit_open","Local model circuit is open. Retry after its cooldown.")
    def health(self):
        models=[]
        for name,p in self.providers:
            h=p.health();models.append({"model":name,"available":bool(h.get("available")),"status":h.get("status"),"circuit":self.breakers[name].status()})
        current=next((x for x in models if x["available"] and x["circuit"]!="open"),None)
        return {"model":current["model"] if current else models[0]["model"],"available":bool(current),"status":current["status"] if current else "model_unavailable","configured_models":models}
