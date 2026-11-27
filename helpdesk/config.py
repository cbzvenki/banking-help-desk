"""Runtime settings, read once from environment variables (see .env.example)."""
from dataclasses import dataclass, field
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    """Minimal .env loader so Windows users can edit a file instead of setting variables."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _f(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


def _i(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return int(default)


@dataclass
class Settings:
    # Hosted <=8B OpenAI-compatible endpoint. Leave LLM_BASE_URL empty for offline mode.
    llm_base_url: str = os.getenv("LLM_BASE_URL", "").rstrip("/")
    llm_api_key: str = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
    llm_model: str = os.getenv("LLM_MODEL", "Qwen/Qwen3-8B")
    llm_max_tokens: int = _i("LLM_MAX_TOKENS", 1024)          # course cap per call
    llm_concurrency: int = _i("LLM_CONCURRENCY", 1)           # course key allows 1 active request
    llm_rpm: int = _i("LLM_REQUESTS_PER_MIN", 55)             # course cap is 60/min per key; keep headroom
    llm_disable_thinking: bool = os.getenv("LLM_DISABLE_THINKING", "true").lower() in ("1", "true", "yes")
    # json_schema = constrained decoding (vLLM / TGI / OpenAI style), json_object = JSON mode, none = prompt only
    llm_json_mode: str = os.getenv("LLM_JSON_MODE", "json_object")
    llm_timeout: float = _f("LLM_TIMEOUT", 90)
    # CA certificate for the course servers (self-signed Caddy CA). Path, relative paths are resolved from the app folder.
    llm_ca_cert: str = os.getenv("LLM_CA_CERT", "")
    embed_base_url: str = os.getenv("EMBED_BASE_URL", os.getenv("LLM_BASE_URL", "")).rstrip("/")
    embed_api_key: str = os.getenv("EMBED_API_KEY", "")
    embed_model: str = os.getenv("EMBED_MODEL", "")
    embed_ca_cert: str = os.getenv("EMBED_CA_CERT", "")
    embed_batch: int = _i("EMBED_BATCH", 16)
    # Cost per query = measured tokens x a documented price table (helpdesk/pricing.py). PRICE_PROFILE picks the row;
    # PRICE_PER_M_INPUT / PRICE_PER_M_OUTPUT (USD per 1M tokens) override it with your own rates.
    price_profile: str = os.getenv("PRICE_PROFILE", "openrouter-qwen3-8b")

    # Agent guard rails
    max_steps: int = _i("AGENT_MAX_STEPS", 10)   # capstone guardrail: at most 10 steps per query
    token_budget: int = _i("AGENT_TOKEN_BUDGET", 12000)
    json_retries: int = _i("AGENT_JSON_RETRIES", 2)
    tool_timeout: float = _f("TOOL_TIMEOUT", 8)

    # Retrieval
    chunking: str = os.getenv("CHUNKING", "section")
    retrieval_mode: str = os.getenv("RETRIEVAL_MODE", "auto")   # auto: dense with bge embeddings, hybrid_rerank with local LSA; or bm25 / dense / hybrid / hybrid_rerank / hybrid_ce
    top_k: int = _i("TOP_K", 4)
    # Optional cross-encoder for RETRIEVAL_MODE=hybrid_ce (see helpdesk/crossencoder.py)
    rerank_model: str = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L6-v2")
    rerank_model_dir: str = os.getenv("RERANK_MODEL_DIR", "")   # folder with tokenizer.json + model.onnx, for machines without internet

    # Serving
    rate_limit_per_min: int = _i("RATE_LIMIT_PER_MIN", 30)
    cache_ttl: int = _i("CACHE_TTL_SECONDS", 900)
    sim_fault_rate: float = _f("SIM_FAULT_RATE", 0.0)
    pdf_dir: Path = field(default_factory=lambda: Path(os.getenv("BANKING_PDF_DIR", ROOT / "data")))   # customer guides + operations knowledge
    logs_dir: Path = field(default_factory=lambda: Path(os.getenv("OPS_LOGS_DIR", ROOT / "data" / "ops-logs")))
    # "Right now" for service-status questions. Empty (the default) means the real date and time in India.
    # The evaluation and the tests pin it to the day of the incident logs, DEMO_NOW=2026-11-20T15:42.
    demo_now: str = os.getenv("DEMO_NOW", "")

    def now(self):
        """The help desk's clock: DEMO_NOW when set, otherwise the real time in India (naive, like the log timestamps)."""
        from datetime import datetime, timedelta, timezone

        if self.demo_now:
            return datetime.fromisoformat(self.demo_now)
        return datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None, second=0, microsecond=0)
    state_dir: Path = field(default_factory=lambda: Path(os.getenv("STATE_DIR", ROOT / ".state")))
    otlp_endpoint: str = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")

    def verify(self, cert):
        """httpx 'verify' value: the course CA file if given, else the system trust store."""
        if not cert:
            return True
        path = Path(cert).expanduser()
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise FileNotFoundError(f"CA certificate not found: {path}")
        import ssl

        return ssl.create_default_context(cafile=str(path))

    @property
    def online(self):
        return bool(self.llm_base_url)

    @property
    def mode_label(self):
        return f"Hosted endpoint · {self.llm_model}" if self.online else "Offline simulator (no LLM key)"


settings = Settings()
settings.state_dir.mkdir(parents=True, exist_ok=True)
