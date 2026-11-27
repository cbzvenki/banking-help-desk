"""FastAPI service: chat (JSON and live server-sent events), guides, retrieval lab, evaluation
results, traces, chats handed to a support agent. Includes per-client rate limiting and a TTL answer cache.

Three portals share this API, each with its own sign-in (helpdesk/bank.py):
  /customer  India National Bank website + chat; general questions open, own accounts after login
  /engineer  support engineer console: incident RCA, masked logs, engineer chat
  /admin     evaluation and operations dashboard
Roles are taken from the signed token, never from the request body."""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import queue
import re
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry import trace
from pydantic import BaseModel, Field

from . import services
from .config import ROOT
from .corpus import words
from .errorlog import classify_result, error_log, log_error
from .retrieval import MODES, Retriever
from .safety import classify_input, mask_sensitive, redact, sanitize_document

tracer = trace.get_tracer("banking-help-desk.server")
STATIC = ROOT / "frontend" / "dist"
EVAL_RESULTS = ROOT / "eval" / "results"


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    session_id: str = Field(default="default", max_length=64, pattern=r"^[\w-]+$")
    previous: str = Field(default="", max_length=600)
    role: str = Field(default="customer", pattern=r"^(customer|engineer)$")
    as_customer: str = Field(default="", max_length=32)   # admin only: test the chat as a demo customer


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    portal: str = Field(pattern=r"^(customer|engineer|admin)$")


class ExplainIn(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    chunking: str = "section"


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class RateLimiter:
    """Token bucket per client: RATE_LIMIT_PER_MIN requests, refilled continuously."""

    def __init__(self, per_minute):
        self.capacity = max(1, per_minute)
        self.rate = self.capacity / 60
        self.buckets = {}
        self.lock = threading.Lock()
        self.rejected = 0

    def take(self, key):
        now = time.monotonic()
        with self.lock:
            tokens, last = self.buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens < 1:
                self.buckets[key] = (tokens, now)
                self.rejected += 1
                return False, 0, (1 - tokens) / self.rate
            self.buckets[key] = (tokens - 1, now)
            return True, int(tokens - 1), 0


class TTLCache:
    def __init__(self, ttl, size=256):
        self.ttl, self.size = ttl, size
        self.data = OrderedDict()
        self.lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key):
        with self.lock:
            item = self.data.get(key)
            if item and time.time() - item[0] < self.ttl:
                self.data.move_to_end(key)
                self.hits += 1
                return item[1]
            self.misses += 1
            return None

    def put(self, key, value):
        with self.lock:
            self.data[key] = (time.time(), value)
            self.data.move_to_end(key)
            while len(self.data) > self.size:
                self.data.popitem(last=False)


def cache_key(question, role="customer", user_id=""):
    # numbers stay in the key: "Was UPI down at 12:30?" must not get the cached answer to "Is UPI down?"
    return hashlib.sha1((role + "|" + user_id + "|" + " ".join(sorted(set(words(question))))
                         + "|" + " ".join(re.findall(r"\d+", question))).encode()).hexdigest()


def cacheable(question, result):
    """Only stand-alone answers/refusals are cached: never follow-ups, actions (handovers) or partial runs."""
    from .agent import FOLLOW, PRONOUN

    return (result["intent"] in ("answer", "refuse") and not result.get("handoff") and result["status"] == "completed"
            and not result.get("offer_agent")   # the offer of a person depends on who is on duty right now
            and not result.get("live_status")   # "is UPI down right now?" depends on the clock
            and not FOLLOW.search(question) and not PRONOUN.search(question))


def create_app():
    svc = services()
    settings = svc.settings
    svc.memory.require_presence = True   # through the website, a chat is handed over only while an engineer is on duty
    app = FastAPI(title="Banking Help Desk", version="2.0")
    limiter = RateLimiter(settings.rate_limit_per_min)
    cache = TTLCache(settings.cache_ttl)
    lab_retrievers = {settings.chunking: svc.retriever}

    def client_key(request):
        return request.headers.get("X-Forwarded-For", request.client.host if request.client else "local").split(",")[0].strip()

    def limited(request):
        ok, remaining, retry = limiter.take(client_key(request))
        if not ok:
            raise HTTPException(429, detail=f"Too many requests. Try again in {retry:.0f}s.", headers={"Retry-After": str(int(retry) + 1)})
        return remaining

    # ---- sign-in -----------------------------------------------------------------------------------
    def user_of(request):
        auth = request.headers.get("Authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else request.query_params.get("token", "")
        return svc.users.verify(token) if token else None

    def need(request, *roles):
        user = user_of(request)
        if not user:
            raise HTTPException(401, "Please sign in.")
        if user["role"] not in roles:
            raise HTTPException(403, "This account cannot use this page.")
        return user

    def chat_identity(body, request):
        """(role, signed-in customer or None) for a chat request, from the token."""
        user = user_of(request)
        if body.role == "engineer":
            if not user or user["role"] not in ("engineer", "admin"):
                raise HTTPException(403, "Sign in to the support engineer console to use the engineer assistant.")
            return "engineer", None
        if user and user["role"] == "customer":
            return "customer", user
        if user and user["role"] == "admin" and body.as_customer:
            demo = svc.users.get(body.as_customer)
            if not demo or demo["role"] != "customer":
                raise HTTPException(400, "Unknown demo customer")
            return "customer", demo
        return "customer", None

    @app.post("/api/auth/login")
    def login(body: LoginIn, request: Request):
        limited(request)
        with tracer.start_as_current_span("auth.login") as span:
            span.set_attribute("auth.portal", body.portal)
            out = svc.users.login(body.username, body.password, body.portal)
            span.set_attribute("auth.ok", bool(out))
        if not out:
            time.sleep(0.3)
            raise HTTPException(401, "Incorrect ID or password for this portal.")
        svc.memory.record_login(out["user"]["id"], out["user"]["name"], out["user"]["role"])
        return out

    @app.get("/api/auth/me")
    def me(request: Request):
        user = user_of(request)
        if not user:
            raise HTTPException(401, "Not signed in")
        return user

    @app.get("/api/customer/accounts")
    def my_accounts(request: Request):
        from .bank import account_summary

        user = need(request, "customer")
        return account_summary(user, svc.ops)

    @app.get("/api/demo-customers")
    def demo_customers(request: Request):
        from .bank import account_summary

        need(request, "admin")
        return [account_summary(svc.users.get(uid), svc.ops) for uid in ("INB1001", "INB1002", "INB1003")]

    def cached_result(body, role, customer):
        if body.previous:
            return None
        if role == "customer" and svc.memory.handoffs(body.session_id, open_only=True):
            return None   # a chat with a person: every message goes to the engineer, never a cached reply
        hit = cache.get(cache_key(body.question, role, customer["id"] if customer else ""))
        if hit:
            with tracer.start_as_current_span("agent.run") as span:
                span.set_attribute("question", redact(body.question)[0][:300])
                span.set_attribute("cache.hit", True)
                span.set_attribute("agent.intent", hit["intent"])
                span.set_attribute("agent.status", "cached")
                trace_id = format(span.get_span_context().trace_id, "032x")
            svc.memory.add_turn(body.session_id, hit["question_redacted"], hit["answer"], hit["intent"],
                                [s["id"] for s in hit["sources"]], trace_id)
            return hit | {"cached": True, "trace_id": trace_id, "latency_ms": 0.5, "tokens": 0, "cost_usd": 0, "llm_calls": 0}
        return None

    @app.get("/api/status")
    def status():
        return {"app": "banking-help-desk", "documents": len(svc.corpus.guides), "topics": len(svc.corpus.topics),
                "skipped": svc.corpus.skipped, "mode": settings.mode_label, "online": settings.online,
                "model": svc.llm.model, "embedder": svc.retriever.embedder.name, "retrieval": settings.retrieval_mode,
                "chunking": settings.chunking, "max_steps": settings.max_steps, "token_budget": settings.token_budget,
                "rate_limit_per_min": settings.rate_limit_per_min, "cache": {"hits": cache.hits, "misses": cache.misses, "ttl": settings.cache_ttl},
                "rate_limited": limiter.rejected, "fault_rate": settings.sim_fault_rate,
                "tools": svc.tools.SPECS, "otlp": bool(settings.otlp_endpoint), "incidents": len(svc.ops.ids), "demo_now": settings.demo_now or "real time",
                "internal_documents": sum(1 for g in svc.corpus.guides.values() if g.audience == "internal")}

    # ---- transaction failures and incident RCA ---------------------------------------------------------
    @app.get("/api/incidents")
    def incidents(request: Request):
        need(request, "engineer", "admin")
        return {"demo_now": settings.demo_now or "real time", "incidents": svc.ops.overview(), "live": svc.ops.live_info(settings.now())}

    @app.get("/api/demo/live-incident")
    def live_incident(request: Request):
        need(request, "admin", "engineer")
        return {"live": svc.ops.live_info(settings.now()), "incidents": [{"id": i["id"], "reported": i["reported"]} for i in svc.ops.overview()]}

    @app.post("/api/demo/live-incident")
    def start_live_incident(body: dict, request: Request):
        """Admin demo control: replay a recorded incident from now, so it is happening live on the real clock."""
        need(request, "admin")
        incident_id = str(body.get("incident_id") or "INC-06").upper()
        if incident_id not in svc.ops.ids:
            raise HTTPException(404, f"Unknown incident {incident_id}")
        cache.data.clear()   # cached answers were given before the outage started
        return {"live": svc.ops.start_live(incident_id, settings.now())}

    @app.delete("/api/demo/live-incident")
    def stop_live_incident(request: Request):
        need(request, "admin")
        svc.ops.stop_live()
        cache.data.clear()
        return {"live": None}

    @app.get("/api/incidents/{incident_id}")
    def incident(incident_id: str, request: Request):
        user = need(request, "engineer", "admin")
        try:
            a = svc.ops.analysis(incident_id)
        except KeyError:
            raise HTTPException(404, "No such incident") from None
        kb = {}
        index = ROOT / "data" / "ops-kb" / "kb_index.json"
        if index.exists():
            for d in json.loads(index.read_text(encoding="utf-8")):
                if d["scenario"] == a["id"]:
                    kb[d["audience"] if d["audience"] == "customer" else ("runbook" if d["title"].startswith("Runbook") else "postmortem")] = {"id": d["id"], "title": d["title"]}
        out = a | {"kb": kb}
        if user["role"] == "engineer":
            from .tools import _mask_all

            out = _mask_all(out)
        return out

    @app.get("/api/incidents/{incident_id}/logs")
    def incident_logs(request: Request, incident_id: str, source: str = "netbanking.log", q: str = "", limit: int = 200, level: str = ""):
        from .incidents.generate import SOURCES

        user = need(request, "engineer", "admin")
        if incident_id not in svc.ops.ids or source not in SOURCES:
            raise HTTPException(404, "No such log")
        text = (svc.ops.folder / incident_id / source).read_text(encoding="utf-8").splitlines()
        try:
            pattern = re.compile(q, re.I) if q else None
        except re.error:
            pattern = re.compile(re.escape(q), re.I)
        rows = [line for line in text if (not pattern or pattern.search(line)) and (not level or level.lower() in line.lower())]
        lines = rows[: max(1, min(limit, 1000))]
        if user["role"] == "engineer":
            lines = [mask_sensitive(line) for line in lines]   # engineers see masked logs only
        return {"source": source, "total": len(text), "matched": len(rows), "lines": lines, "masked": user["role"] == "engineer"}

    @app.get("/api/transactions/{ref}")
    def transaction(ref: str, request: Request):
        user = need(request, "engineer", "admin")
        if not re.fullmatch(r"TXN-(?:MB|NB)-[A-Za-z0-9]{6}", ref):
            raise HTTPException(400, "Not a transaction reference")
        t = svc.ops.transaction(ref)
        if not t:
            raise HTTPException(404, "Transaction not found")
        if user["role"] == "engineer":
            from .tools import _mask_all

            t = _mask_all(t)
        return t

    def resolution(result):
        """How a question ended, in words an auditor reads."""
        if result.get("relayed"):
            return "Sent to the engineer"
        if result.get("handoff"):
            return "Handed to an engineer"
        if result.get("handoff_reason") == "no_agent":
            return "No engineer available"
        if result.get("refusal") == "no_guide":
            return "No answer in the guides"
        intent = result.get("intent")
        if intent == "refuse":
            return "Declined"
        if intent == "clarify":
            return "Asked to clarify"
        if result.get("small_talk"):
            return "Greeting"
        if intent == "answer":
            return "Answered from guides" if result.get("sources") else "Answered from bank systems"
        return (intent or "unknown").capitalize()

    def audit(body, request, role, result):
        """Audit trail row for one question: the asker is the signed-in user of this portal, else a visitor."""
        try:
            user = user_of(request)
            svc.memory.add_audit(body.session_id, user, role if not user else user["role"],
                                 result.get("question_redacted") or redact(body.question)[0], resolution(result),
                                 (result.get("handoff") or {}).get("id", "") or result.get("relayed_to", ""), result.get("trace_id", ""))
        except Exception:   # the audit trail never breaks a customer's chat
            pass
        category = classify_result(result)
        if category:
            log_error(category, f"{resolution(result)}: {result.get('question_redacted') or redact(body.question)[0]}"[:300],
                      source=f"chat:{role}", session=body.session_id)

    @app.post("/api/chat")
    def chat(body: ChatIn, request: Request):
        limited(request)
        role, customer = chat_identity(body, request)
        hit = cached_result(body, role, customer)
        if hit:
            audit(body, request, role, hit)
            return hit
        try:
            result = svc.agent.run(body.question, session_id=body.session_id, previous=body.previous or None, role=role, user=customer)
        except Exception as error:
            log_error("request_failed", f"{type(error).__name__}: {error}", source=f"chat:{role}", session=body.session_id)
            raise
        if cacheable(body.question, result) and not body.previous:
            cache.put(cache_key(body.question, role, customer["id"] if customer else ""), result)
        audit(body, request, role, result)
        return result

    @app.post("/api/chat/stream")
    def chat_stream(body: ChatIn, request: Request):
        remaining = limited(request)
        role, customer = chat_identity(body, request)
        hit = cached_result(body, role, customer)

        def events():
            if hit:
                audit(body, request, role, hit)
                yield f"data: {json.dumps({'type': 'cache', 't_ms': 0})}\n\n"
                yield f"data: {json.dumps({'type': 'final', 'result': hit})}\n\n"
                return
            q = queue.Queue()

            def work():
                try:
                    result = svc.agent.run(body.question, session_id=body.session_id, previous=body.previous or None, emit=q.put,
                                           role=role, user=customer)
                    if cacheable(body.question, result) and not body.previous:
                        cache.put(cache_key(body.question, role, customer["id"] if customer else ""), result)
                    audit(body, request, role, result)
                except Exception as error:
                    log_error("request_failed", f"{type(error).__name__}: {error}", source=f"chat:{role}", session=body.session_id)
                    q.put({"type": "error", "message": f"The assistant hit an error: {type(error).__name__}"})
                q.put(None)

            threading.Thread(target=work, daemon=True).start()
            while True:
                event = q.get()
                if event is None:
                    break
                yield f"data: {json.dumps(event, default=str)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-RateLimit-Remaining": str(remaining)})

    @app.get("/api/topics")
    def topics(request: Request):
        need(request, "admin")
        return [{"topic": t, "count": len(ids), "guides": [{"id": g, "title": svc.corpus.guides[g].title} for g in ids]}
                for t, ids in sorted(svc.corpus.topics.items())]

    @app.get("/api/guide/{gid}")
    def guide(gid: str, request: Request):
        g = svc.corpus.guides.get(gid)
        if not g:
            raise HTTPException(404, "No such guide")
        if g.audience == "internal":
            need(request, "engineer", "admin")   # runbooks and postmortems are never served to customers
        return g.public()

    @app.get("/guide/{gid}")
    def guide_pdf(gid: str, request: Request, download: bool = False):
        g = svc.corpus.guides.get(gid)
        if not g:
            raise HTTPException(404, "No such guide")
        if g.audience == "internal":
            need(request, "engineer", "admin")
        path = (svc.corpus.folder / g.path).resolve()
        if not path.is_relative_to(svc.corpus.folder) or not path.exists():
            raise HTTPException(404, "No such guide")
        if download:   # the customer chat offers the guide as a download instead of opening a PDF window
            name = re.sub(r"[^A-Za-z0-9]+", "-", g.title).strip("-")[:60] or g.id
            return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="INB-{name}.pdf"'})
        return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": "inline"})

    @app.post("/api/retrieval/explain")
    def explain(body: ExplainIn, request: Request):
        need(request, "admin")
        limited(request)
        if body.chunking not in ("doc", "section", "section_bare", "window"):
            raise HTTPException(400, "unknown chunking")
        if body.chunking not in lab_retrievers:
            lab_retrievers[body.chunking] = Retriever(svc.corpus, settings, chunking=body.chunking, embedder=svc.retriever.embedder)
        r = lab_retrievers[body.chunking]
        _, stages = r.search(body.query, mode="hybrid_rerank", k=10, explain=True)
        title = lambda gid: svc.corpus.guides[gid].title
        out = {k: [{"id": gid, "title": title(gid), "score": s} for gid, s in v] for k, v in stages.items() if k != "features"}
        return {"query": body.query, "terms": r.query_terms(body.query), "stages": out, "features": stages.get("features", {}),
                "chunking": body.chunking, "chunks": len(r.chunks)}

    @app.post("/api/safety/check")
    def safety_check(body: TextIn, request: Request):
        need(request, "admin")
        clean, pii = redact(body.text)
        doc_clean, removed = sanitize_document(body.text)
        return {"redacted": clean, "pii": pii, "input_category": classify_input(clean) or "pass", "document_sanitised": doc_clean,
                "removed_sentences": removed}

    @app.get("/api/eval/{name}")
    def eval_results(name: str, request: Request):
        need(request, "admin")
        if not re.fullmatch(r"[a-z_]+", name):
            raise HTTPException(404)
        path = EVAL_RESULTS / f"{name}.json"
        if not path.exists():
            raise HTTPException(404, f"Run python -m eval.run_all to create {name}.json")
        return JSONResponse(json.loads(path.read_text(encoding="utf-8")))

    @app.get("/api/errors")
    def errors(request: Request, limit: int = 100, category: str = ""):
        """Admin error log: counts by category and severity, and the most recent errors (personal details redacted)."""
        need(request, "admin")
        log = error_log()
        svc.memory.expire_handoffs()   # requests that ran out of time show up even if no one polled them
        return {**log.summary(), "recent": log.recent(min(limit, 500), category or None)}

    @app.get("/api/audit")
    def audit_log(request: Request, limit: int = 200):
        """Admin audit trail: one row per question, with who asked, when they signed in, and how it ended.
        A hand-over shows its live state: waiting, with which engineer, or resolved by whom."""
        need(request, "admin")
        return svc.memory.audit(min(limit, 500), live=True)

    @app.get("/api/traces")
    def traces(request: Request, limit: int = 60):
        need(request, "admin")
        return svc.traces.list_traces(min(limit, 200))

    @app.get("/api/traces/{trace_id}")
    def trace_detail(trace_id: str, request: Request):
        need(request, "admin")
        if not re.fullmatch(r"[0-9a-f]{32}", trace_id):
            raise HTTPException(404)
        return svc.traces.get_trace(trace_id)

    # ---- human-in-the-loop: chats handed to a support agent ---------------------------------------
    def matched_issue(incident_id):
        """The logged incident this chat matched: the error the customer hit, why, and a reply the agent can send."""
        if not incident_id:
            return None
        try:
            a = svc.tools.analyze_incident(incident_id)
        except Exception:
            return None
        ev = a["evidence"][0] if a["evidence"] else {}
        live = svc.ops.live_info(settings.now())
        if live and live["id"] == a["incident"]:
            # a live replay: the window is now; the log lines are the recorded ones it replays
            a = {**a, "detected": {"start": live["since"][11:16], "end": live["until"][11:16]}}
        return {"incident": a["incident"], "window": f"{a['detected']['start']}–{a['detected']['end']}", "error": ev.get("signal", ""),
                "live": bool(live and live["id"] == a["incident"]),
                "error_line": ev.get("example", ""), "where": ev.get("where", ""), "root_cause": a["root_cause"]["label"],
                "confidence": a["root_cause"].get("confidence"), "affected": a["affected"][:4],
                "suggested_reply": f"You were affected by a known issue between {a['detected']['start']} and {a['detected']['end']}: "
                                   f"{a['customer_message']}"}

    def suggested_guides(text):
        """Guides the agent can answer from, with a ready-to-send reply built from their steps.
        Only close matches are shown: a weak guide suggestion is worse than none for a person writing a reply."""
        out = []
        hits = svc.retriever.search(text, k=5)
        top = hits[0]["score"] if hits else 0
        hits = [h for h in hits if h["score"] >= max(0.45, 0.7 * top)][:3]
        for hit in hits:
            g = svc.corpus.guides[hit["guide_id"]].public()
            steps = [x for x in g["sections"][:2] if x]
            out.append({"id": g["id"], "title": g["title"], "score": hit["score"], "steps": steps,
                        "reply": f"{g['title']}:\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(steps, 1))
                                 + (f"\nWhat to check next: {g['sections'][2]}" if len(g["sections"]) > 2 and g["sections"][2] else "")})
        return out

    def handoff_view(h, staff):
        """A handed-over chat as staff see it: the conversation so far and the agent's replies, masked for engineers."""
        turns = svc.memory.history(h["session"], 20)
        convo = [{"ts": t["ts"], "sender": "customer", "text": t["question"]} for t in turns] + \
                [{"ts": t["ts"] + 0.001, "sender": "assistant", "text": t["answer"]} for t in turns] + \
                [{"ts": m["ts"], "sender": m["sender"], "text": m["text"]} for m in svc.memory.handoff_messages(h["id"])]
        convo.sort(key=lambda m: m["ts"])
        out = {**h, "conversation": convo, "matched_issue": matched_issue(h.get("incident")),
               "suggested_guides": suggested_guides(h["summary"])}
        if staff == "engineer":
            from .tools import _mask_all

            out = _mask_all(out)
        return out

    @app.get("/api/handoffs")
    def handoffs(request: Request, open_only: bool = False):
        user = need(request, "engineer", "admin")
        # a cancelled request (nobody accepted it in time) leaves the engineers' list; the audit log keeps it
        items = [handoff_view(h, user["role"]) for h in svc.memory.handoffs(open_only=open_only) if h["status"] != "cancelled"]
        return {"waiting": sum(h["status"] == "waiting_for_agent" for h in items), "items": items,
                "on_duty": svc.memory.agents_on_duty()}

    @app.post("/api/agents/presence")
    def presence(body: dict, request: Request):
        """The engineer console's heartbeat: who is signed in and taking customer chats."""
        user = need(request, "engineer")
        svc.memory.agent_seen(user["id"], user["name"], bool(body.get("available", True)))
        return {"available": bool(body.get("available", True)), "on_duty": svc.memory.agents_on_duty()}

    @app.post("/api/handoffs/{handoff_id}/accept")
    def handoff_accept(handoff_id: str, request: Request):
        user = need(request, "engineer", "admin")
        h = svc.memory.handoff(handoff_id)
        if not h:
            raise HTTPException(404, "No such conversation")
        if h["status"] == "cancelled":
            raise HTTPException(410, "This chat request was cancelled because nobody accepted it in time")
        if h.get("agent") and h["agent"] != user["name"]:
            raise HTTPException(409, f"{h['agent']} has already accepted this chat")
        with tracer.start_as_current_span("hitl.accepted") as span:
            span.set_attribute("handoff.id", handoff_id)
            span.set_attribute("handoff.agent", user["id"])
            svc.memory.accept_handoff(handoff_id, user["name"])
        return handoff_view(svc.memory.handoff(handoff_id), user["role"])

    @app.post("/api/handoffs/{handoff_id}/reply")
    def handoff_reply(handoff_id: str, body: dict, request: Request):
        user = need(request, "engineer", "admin")
        h = svc.memory.handoff(handoff_id)
        if not h:
            raise HTTPException(404, "No such conversation")
        if h["status"] == "cancelled":
            raise HTTPException(410, "This chat request was cancelled because nobody accepted it in time")
        text = redact(str(body.get("text", "")).strip())[0][:1000]
        if not text:
            raise HTTPException(400, "Write a reply first")
        if h.get("agent") and h["agent"] != user["name"]:
            raise HTTPException(409, f"{h['agent']} is handling this chat")
        svc.memory.accept_handoff(handoff_id, user["name"])   # replying to a chat nobody accepted yet takes it
        with tracer.start_as_current_span("hitl.agent_reply") as span:
            span.set_attribute("handoff.id", handoff_id)
            span.set_attribute("handoff.agent", user["id"])
            svc.memory.add_handoff_message(handoff_id, f"agent:{user['name']}", text, status="agent_replied")
        return handoff_view(svc.memory.handoff(handoff_id), user["role"])

    @app.post("/api/handoffs/{handoff_id}/resolve")
    def handoff_resolve(handoff_id: str, request: Request):
        user = need(request, "engineer", "admin")
        if not svc.memory.handoff(handoff_id):
            raise HTTPException(404, "No such conversation")
        with tracer.start_as_current_span("hitl.resolved") as span:
            span.set_attribute("handoff.id", handoff_id)
            span.set_attribute("handoff.agent", user["id"])
            svc.memory.set_handoff_status(handoff_id, "resolved")
        return handoff_view(svc.memory.handoff(handoff_id), user["role"])

    @app.get("/api/chat/{session_id}/agent")
    def agent_messages(session_id: str, after: int = 0):
        """What the customer's chat polls: replies a support agent wrote in this conversation (by session id)."""
        hs = svc.memory.handoffs(session_id)
        msgs = [{"id": m["id"], "ts": m["ts"], "from": m["sender"].split(":", 1)[-1], "text": m["text"]}
                for h in hs for m in svc.memory.handoff_messages(h["id"], after) if m["sender"].startswith("agent:")]
        h = hs[0] if hs else None
        # the customer sees the status and which support agent joined, never the staff-side summary or reason
        view = {k: h[k] for k in ("id", "status", "agent", "ts")} if h else None
        return {"handoff": view, "messages": sorted(msgs, key=lambda m: m["id"])}

    @app.get("/api/session/{session_id}")
    def session(session_id: str):
        return svc.memory.history(session_id, 50)

    @app.delete("/api/session/{session_id}")
    def clear_session(session_id: str):
        svc.memory.clear(session_id)
        return {"cleared": True}

    if (STATIC / "assets").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        index = STATIC / "index.html"
        if index.exists():
            file = (STATIC / path).resolve()
            if path and file.is_file() and file.is_relative_to(STATIC.resolve()):
                return FileResponse(file)
            return HTMLResponse(index.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>Front end not built</h1><p>Run <code>npm install && npm run build</code> in frontend/.</p>", 503)

    return app
