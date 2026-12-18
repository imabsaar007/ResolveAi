import os
from urllib.parse import urlparse
from ipaddress import ip_address, ip_network
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./resolveai.db"
    jwt_secret: str = "local-development-only-change-this-before-network-use"
    app_env: str = "development"
    cookie_secure: bool = False
    browser_origins: tuple[str,...] = ("http://localhost:3000","http://127.0.0.1:3000","http://localhost:8000","http://127.0.0.1:8000")
    access_minutes: int = 15
    refresh_days: int = 7
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:1.5b"
    ollama_timeout_seconds: float = 45.0
    agent_timeout_seconds: float = 90.0
    agent_concurrency: int = 1
    task_mode: str = "local"
    broker_url: str = "amqp://resolveai:resolveai_local@127.0.0.1:5672//"
    valkey_url: str = ""
    task_max_attempts: int = 3
    task_lease_seconds: int = 90
    task_dispatch_seconds: int = 15
    task_retry_base: float = 2.0
    task_retry_max: float = 60.0
    task_pending_limit: int = 40
    cache_ttl_seconds: int = 900
    cache_namespace: str = "resolveai-v1"
    fallback_model: str = ""
    breaker_failures: int = 3
    breaker_cooldown_seconds: int = 30
    approval_minutes: int = 30
    embedding_model: str = "nomic-embed-text"
    embedding_dimension: int = 768
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_local_path: str = ""
    reranker_model_path: str = ""
    dense_min_score: float = .55
    keyword_min_coverage: float = .35
    rag_context_tokens: int = 1800

    def __post_init__(self):
        if self.app_env not in {"development","production","test"}:
            raise ValueError("APP_ENV must be development, production or test")
        if not 1<=self.access_minutes<=60 or not 1<=self.refresh_days<=30:
            raise ValueError("Invalid session lifetime")
        if self.app_env=="production" and (self.jwt_secret==type(self).jwt_secret or len(self.jwt_secret)<32 or not self.cookie_secure):
            raise ValueError("Production requires a unique strong JWT secret and secure cookies")
        if not self.browser_origins or len(self.browser_origins)>16:
            raise ValueError("Configure 1–16 exact browser origins")
        for origin in self.browser_origins:
            url=urlparse(origin)
            if url.scheme not in {"http","https"} or not url.hostname or url.username or url.password or url.path or url.query or url.fragment or "*" in origin:
                raise ValueError("BROWSER_ORIGINS requires exact scheme://host[:port] entries")
            if self.app_env=="production" and url.scheme!="https":
                raise ValueError("Production browser origins must use HTTPS")
        address=urlparse(self.ollama_url)
        host=address.hostname
        local=host in {"localhost","host.docker.internal","ollama"}
        if not local and host:
            try:
                ip=ip_address(host)
                local=bool(ip.is_loopback or (ip.version==4 and (ip in ip_network("10.0.0.0/8") or ip in ip_network("172.16.0.0/12") or ip in ip_network("192.168.0.0/16"))))
            except ValueError:
                local=False
        if not local or address.scheme!="http" or address.username or address.password or address.path not in {"","/"} or address.query or address.fragment:
            raise ValueError("OLLAMA_URL must be an operator-configured local HTTP address.")
        if not (0 < self.ollama_timeout_seconds < self.agent_timeout_seconds <= 180 and 1 <= self.agent_concurrency <= 4):
            raise ValueError("Invalid agent execution limits.")
        if not self.ollama_model or len(self.ollama_model)>100:
            raise ValueError("Invalid local model name.")
        q=urlparse(self.qdrant_url)
        qlocal=q.hostname in {"localhost","host.docker.internal","qdrant","ollama"}
        if not qlocal and q.hostname:
            try:
                ip=ip_address(q.hostname)
                qlocal=ip.is_loopback or (ip.version==4 and any(ip in ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))
            except ValueError: qlocal=False
        if not qlocal or q.scheme!="http" or q.username or q.password or q.path not in {"","/"} or q.query or q.fragment:
            raise ValueError("QDRANT_URL must be a configured local HTTP address.")
        if self.task_mode not in {"local","celery"}:raise ValueError("TASK_MODE must be local or celery")
        if self.task_mode=="celery" and self.qdrant_local_path:raise ValueError("Celery mode requires shared Qdrant server, not embedded Qdrant.")
        if not 1<=self.task_max_attempts<=5 or not 15<=self.task_lease_seconds<=900 or not 2<=self.task_dispatch_seconds<=120 or not 0.1<=self.task_retry_base<=self.task_retry_max<=600 or not 1<=self.task_pending_limit<=200:raise ValueError("Invalid task limits")
        if not 10<=self.cache_ttl_seconds<=86400 or not self.cache_namespace or len(self.cache_namespace)>64 or not 1<=self.breaker_failures<=10 or not 1<=self.breaker_cooldown_seconds<=300:raise ValueError("Invalid cache or breaker settings")
        if len(self.fallback_model)>100 or self.fallback_model==self.ollama_model:raise ValueError("Fallback model must be a distinct local model")
        def local_service(url,scheme,names):
            a=urlparse(url)
            local=a.hostname in {"localhost","host.docker.internal",*names}
            if not local and a.hostname:
                try:
                    ip=ip_address(a.hostname)
                    local=ip.is_loopback or (ip.version==4 and any(ip in ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))
                except ValueError:local=False
            return local and a.scheme==scheme and not a.query and not a.fragment
        if self.task_mode=="celery" and not local_service(self.broker_url,"amqp",{"rabbitmq"}):raise ValueError("Configure local RabbitMQ AMQP URL")
        if self.valkey_url and not local_service(self.valkey_url,"redis",{"valkey","redis"}):raise ValueError("Configure local Valkey Redis URL")
        if not 1<=self.approval_minutes<=1440:raise ValueError("Invalid approval lifetime.")
        if not self.embedding_model or len(self.embedding_model)>100 or not 1<=self.embedding_dimension<=4096:
            raise ValueError("Invalid embedding configuration.")
        if not 0<=self.dense_min_score<=1 or not 0<self.keyword_min_coverage<=1 or not 200<=self.rag_context_tokens<=2200:
            raise ValueError("Invalid RAG confidence or context budget.")

    @classmethod
    def load(cls):
        s = cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            jwt_secret=os.getenv("JWT_SECRET", cls.jwt_secret),
            app_env=os.getenv("APP_ENV", cls.app_env),
            cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
            browser_origins=tuple(x.strip() for x in os.getenv("BROWSER_ORIGINS",",".join(cls.browser_origins)).split(",") if x.strip()),
            access_minutes=int(os.getenv("ACCESS_MINUTES",cls.access_minutes)),
            refresh_days=int(os.getenv("REFRESH_DAYS",cls.refresh_days)),
            ollama_url=os.getenv("OLLAMA_URL", cls.ollama_url),
            ollama_model=os.getenv("OLLAMA_MODEL", cls.ollama_model),
            ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", cls.ollama_timeout_seconds)),
            agent_timeout_seconds=float(os.getenv("AGENT_TIMEOUT_SECONDS", cls.agent_timeout_seconds)),
            agent_concurrency=int(os.getenv("AGENT_CONCURRENCY", cls.agent_concurrency)),
            task_mode=os.getenv("TASK_MODE",cls.task_mode),
            broker_url=os.getenv("BROKER_URL",cls.broker_url),
            valkey_url=os.getenv("VALKEY_URL",cls.valkey_url),
            task_max_attempts=int(os.getenv("TASK_MAX_ATTEMPTS",cls.task_max_attempts)),
            task_lease_seconds=int(os.getenv("TASK_LEASE_SECONDS",cls.task_lease_seconds)),
            task_dispatch_seconds=int(os.getenv("TASK_DISPATCH_SECONDS",cls.task_dispatch_seconds)),
            task_retry_base=float(os.getenv("TASK_RETRY_BASE",cls.task_retry_base)),
            task_retry_max=float(os.getenv("TASK_RETRY_MAX",cls.task_retry_max)),
            task_pending_limit=int(os.getenv("TASK_PENDING_LIMIT",cls.task_pending_limit)),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS",cls.cache_ttl_seconds)),
            cache_namespace=os.getenv("CACHE_NAMESPACE",cls.cache_namespace),
            fallback_model=os.getenv("OLLAMA_FALLBACK_MODEL",cls.fallback_model),
            breaker_failures=int(os.getenv("BREAKER_FAILURES",cls.breaker_failures)),
            breaker_cooldown_seconds=int(os.getenv("BREAKER_COOLDOWN_SECONDS",cls.breaker_cooldown_seconds)),
            approval_minutes=int(os.getenv("APPROVAL_MINUTES",cls.approval_minutes)),
            embedding_model=os.getenv("EMBEDDING_MODEL", cls.embedding_model),
            embedding_dimension=int(os.getenv("EMBEDDING_DIMENSION", cls.embedding_dimension)),
            qdrant_url=os.getenv("QDRANT_URL", cls.qdrant_url),
            qdrant_local_path=os.getenv("QDRANT_LOCAL_PATH", cls.qdrant_local_path),
            reranker_model_path=os.getenv("RERANKER_MODEL_PATH", cls.reranker_model_path),
            dense_min_score=float(os.getenv("DENSE_MIN_SCORE", cls.dense_min_score)),
            keyword_min_coverage=float(os.getenv("KEYWORD_MIN_COVERAGE", cls.keyword_min_coverage)),
            rag_context_tokens=int(os.getenv("RAG_CONTEXT_TOKENS", cls.rag_context_tokens)),
        )
        if s.app_env != "development" and (s.jwt_secret == cls.jwt_secret or len(s.jwt_secret) < 32 or not s.cookie_secure):
            raise RuntimeError("Non-development requires a unique strong JWT secret and secure cookies.")
        return s
