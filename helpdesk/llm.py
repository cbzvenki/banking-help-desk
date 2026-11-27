"""Chat-completions client for the hosted <=8B endpoint, plus the JSON guard that makes a small
model usable for planning and tool calls.

JSON guard pipeline for every structured call:
  1. constrained decoding when the server supports it (response_format json_schema / json_object)
  2. tolerant extraction: strip code fences and prose, take the first balanced {...}
  3. cheap repairs: single quotes, trailing commas, Python literals
  4. pydantic schema validation
  5. on failure, retry with the validation error fed back to the model (AGENT_JSON_RETRIES)
"""
from dataclasses import dataclass, field
from collections import deque
import json
import re
import threading
import time

from opentelemetry import trace

from .errorlog import log_error
from .schemas import SCHEMAS

tracer = trace.get_tracer("banking-help-desk.llm")


@dataclass
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    model: str
    measured: bool = False      # True when the counts come from the endpoint's usage block, False when estimated


@dataclass
class Usage:
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    json_repairs: int = 0
    json_retries: int = 0
    json_failures: int = 0
    measured_calls: int = 0     # calls whose token counts the endpoint reported
    estimated_calls: int = 0    # calls whose counts were estimated (offline simulator, or no usage block)
    events: list = field(default_factory=list)

    def add(self, result):
        self.calls += 1
        self.tokens_in += result.tokens_in
        self.tokens_out += result.tokens_out
        if getattr(result, "measured", False):
            self.measured_calls += 1
        else:
            self.estimated_calls += 1

    @property
    def total(self):
        return self.tokens_in + self.tokens_out


def estimate_tokens(text):
    return max(1, len(text) // 4)


THINK = re.compile(r"<think>.*?(?:</think>|$)", re.S)


class EndpointLLM:
    """Any OpenAI-compatible /chat/completions server (vLLM, TGI, Ollama, LiteLLM, the course gateway).

    Built for the course limits (Qwen/Qwen3-8B on a shared VM): one active request per key, 60 requests
    a minute, 8192-token context, max_tokens <= 1024. Requests are queued through a process-wide
    semaphore, paced by a sliding-window limiter, and 429/5xx responses are retried after 2, 4, 8 s.
    Qwen3's thinking mode is switched off (it wastes the 1024-token output cap) and any <think> block is stripped.
    """

    _gate = None
    _window = deque()
    _window_lock = threading.Lock()

    def __init__(self, settings):
        import httpx

        self.settings = settings
        self.model = settings.llm_model
        self.client = httpx.Client(timeout=settings.llm_timeout, verify=settings.verify(settings.llm_ca_cert))
        self.url = settings.llm_base_url + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
        self.json_mode = settings.llm_json_mode
        self.online = True
        self.unsupported = set()          # optional request fields this server rejected (learned at runtime)
        if EndpointLLM._gate is None:
            EndpointLLM._gate = threading.BoundedSemaphore(max(1, settings.llm_concurrency))

    def _pace(self):
        """Sliding 60-second window so we stay under the per-key requests-per-minute limit."""
        limit = max(1, self.settings.llm_rpm)
        while True:
            with self._window_lock:
                now = time.monotonic()
                while self._window and now - self._window[0] > 60:
                    self._window.popleft()
                if len(self._window) < limit:
                    self._window.append(now)
                    return
                wait = 60 - (now - self._window[0]) + 0.05
            time.sleep(wait)

    def _body(self, messages, role, schema, temperature, max_tokens):
        msgs = [dict(m) for m in messages]
        body = {"model": self.model, "messages": msgs, "temperature": temperature,
                "max_tokens": max(1, min(int(max_tokens), self.settings.llm_max_tokens))}
        if self.settings.llm_disable_thinking:
            if "chat_template_kwargs" not in self.unsupported:
                body["chat_template_kwargs"] = {"enable_thinking": False}
            else:   # Qwen3 soft switch when the server does not accept chat_template_kwargs
                last = next(m for m in reversed(msgs) if m["role"] == "user")
                last["content"] = last["content"] + " /no_think"
        if schema is not None and "response_format" not in self.unsupported:
            if self.json_mode == "json_schema":
                body["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": role.replace(":", "_"), "schema": SCHEMAS[schema].model_json_schema()}}
            elif self.json_mode == "json_object":
                body["response_format"] = {"type": "json_object"}
        return body

    def chat(self, messages, *, role="chat", schema=None, temperature=0.2, max_tokens=600, context=None, attempt=0):
        start = time.perf_counter()
        delays = [2, 4, 8]
        tries = 0
        with self._gate:                 # the course key allows ONE active request: queue the rest
            waited = (time.perf_counter() - start) * 1000
            while True:
                body = self._body(messages, role, schema, temperature, max_tokens)
                self._pace()
                try:
                    response = self.client.post(self.url, headers=self.headers, json=body)
                except Exception as error:
                    if tries >= len(delays):
                        log_error("llm_http_error", f"{role}: {type(error).__name__}: {error}", source="llm")
                        raise
                    log_error("llm_retry", f"{role}: {type(error).__name__}, retry {tries + 1} of {len(delays)}", source="llm")
                    time.sleep(delays[tries])
                    tries += 1
                    continue
                if response.status_code == 400:
                    # learn which optional fields this server rejects, drop one, and resend
                    field = next((f for f in ("chat_template_kwargs", "response_format") if f in body), None)
                    if field:
                        self.unsupported.add(field)
                        continue
                if response.status_code in (429, 500, 502, 503, 504) and tries < len(delays):
                    log_error("llm_retry", f"{role}: HTTP {response.status_code}, retry {tries + 1} of {len(delays)}", source="llm")
                    retry_after = response.headers.get("Retry-After", "")
                    time.sleep(float(retry_after) if retry_after.replace(".", "", 1).isdigit() else delays[tries])
                    tries += 1
                    continue
                if response.status_code >= 400:
                    log_error("llm_http_error", f"{role}: HTTP {response.status_code} after {tries} retries", source="llm")
                response.raise_for_status()
                data = response.json()
                break
        message = data["choices"][0]["message"]
        text = THINK.sub("", message.get("content") or "").strip()
        usage = data.get("usage") or {}
        measured = isinstance(usage.get("prompt_tokens"), int) and isinstance(usage.get("completion_tokens"), int)
        # the server's own counts; an estimate only when it sends no usage block (flagged, never silently mixed in)
        result = LLMResult(text, usage["prompt_tokens"] if measured else estimate_tokens(json.dumps(messages)),
                           usage["completion_tokens"] if measured else estimate_tokens(text),
                           (time.perf_counter() - start) * 1000, self.model, measured)
        result.queue_ms = waited
        result.retries = tries
        return result


# ------------------------------------------------------------------------------------------------
def extract_json(text):
    """Return (obj, repaired?) or raise ValueError. Handles the usual small-model wrappers."""
    raw = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if fenced:
        raw = fenced.group(1)
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth, end, in_str, esc = 0, None, False, False
    for i, ch in enumerate(raw[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    candidate = raw[start:end] if end else raw[start:] + "}" * max(depth, 1)
    repaired = candidate != text.strip()
    try:
        return json.loads(candidate), repaired
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r",\s*([}\]])", r"\1", candidate)
    fixed = re.sub(r"\bTrue\b", "true", re.sub(r"\bFalse\b", "false", re.sub(r"\bNone\b", "null", fixed)))
    if "'" in fixed and '"' not in fixed:
        fixed = fixed.replace("'", '"')
    try:
        return json.loads(fixed), True
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON: {error.msg} at char {error.pos}") from None


def call_json(llm, messages, schema, *, role, usage, context=None, retries=2, temperature=0.2, max_tokens=600):
    """Structured call with validation + feedback retries. Returns (pydantic object | None, last_text)."""
    model_cls = SCHEMAS[schema]
    history = list(messages)
    last = ""
    for attempt in range(retries + 1):
        with tracer.start_as_current_span(f"llm.{role}") as span:
            result = llm.chat(history, role=role, schema=schema, temperature=temperature, max_tokens=max_tokens,
                              context=context, attempt=attempt)
            usage.add(result)
            last = result.text
            span.set_attribute("llm.model", result.model)
            span.set_attribute("llm.role", role)
            span.set_attribute("llm.tokens_in", result.tokens_in)
            span.set_attribute("llm.tokens_out", result.tokens_out)
            span.set_attribute("llm.tokens_measured", bool(getattr(result, "measured", False)))
            span.set_attribute("llm.attempt", attempt)
            span.set_attribute("llm.latency_ms", round(result.latency_ms, 1))
            if getattr(result, "queue_ms", 0):
                span.set_attribute("llm.queue_ms", round(result.queue_ms, 1))
            if getattr(result, "retries", 0):
                span.set_attribute("llm.http_retries", result.retries)
            span.set_attribute("llm.output", result.text[:1500])
            try:
                obj, repaired = extract_json(result.text)
                parsed = model_cls.model_validate(obj)
                if repaired:
                    usage.json_repairs += 1
                    usage.events.append({"type": "json_repaired", "role": role})
                    span.set_attribute("json.repaired", True)
                return parsed, last
            except Exception as error:  # ValueError or pydantic ValidationError
                message = str(error).splitlines()[0][:300]
                span.set_attribute("json.error", message)
                usage.events.append({"type": "json_invalid", "role": role, "error": message, "attempt": attempt})
                if attempt < retries:
                    usage.json_retries += 1
                    history = list(messages) + [
                        {"role": "assistant", "content": result.text[:1200]},
                        {"role": "user", "content": f"That output was rejected: {message}. Reply with ONLY one valid JSON "
                                                    f"object matching this schema, no prose: {json.dumps(model_cls.model_json_schema())[:1500]}"},
                    ]
    usage.json_failures += 1
    log_error("llm_bad_json", f"{role}: output still invalid after {retries} retries", source="llm", detail={"output": last[:300]})
    return None, last


def make_llm(settings):
    if settings.online:
        return EndpointLLM(settings)
    from .simulator import SimulatedLLM

    return SimulatedLLM(settings)
