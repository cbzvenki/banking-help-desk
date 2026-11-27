"""The app's own error log: every failure or degraded answer, classified by category and severity.

Each error is written twice:
  * .state/errors.db (SQLite) - what the admin Error log page and the error report read;
  * .state/logs/errors.log    - JSON lines in a rotating file (1 MB x 5), for tail / grep / log shippers.

    from helpdesk.errorlog import log_error
    log_error("tool_error", "check_transaction timed out after 8s", source="tools", session=session_id)

Messages are passed through the PII redactor before they are stored, so the log never holds a card number,
phone number or e-mail address.
"""
from collections import Counter
import json
import logging
from logging.handlers import RotatingFileHandler
import sqlite3
import time
from threading import Lock

# category: (label, severity, what it means, what the app does about it)
CATEGORIES = {
    "request_failed": ("Request failed", "critical", "An unexpected exception ended a chat request.",
                       "The customer sees a short error message; the full error is logged here."),
    "llm_http_error": ("Model endpoint error", "high", "The hosted model endpoint failed (HTTP error or network) after all retries.",
                       "The request fails and is logged as a failed request too."),
    "llm_bad_json": ("Model output unusable", "medium", "The model's JSON stayed invalid after the repair and the feedback retries.",
                     "The agent falls back to its safe default for that step (for example a grounded guide answer)."),
    "embedding_fallback": ("Embedding endpoint down", "medium", "The embedding endpoint failed at start-up or at query time.",
                           "Retrieval switches to the local vectors with hybrid + rerank for the rest of the session."),
    "tool_error": ("Tool error", "medium", "A tool failed, timed out or got bad arguments.",
                   "The agent retries once where it can (search without the topic filter) and tells the customer what it could not check."),
    "budget_stop": ("Step or token budget reached", "medium", "The agent hit its step, token or time guard before finishing.",
                    "It answers with what it has; handing over to a person is never cut off."),
    "handoff_cancelled": ("Hand-over cancelled", "medium", "No engineer accepted a customer's chat request within the time limit, or none was left on duty.",
                          "The customer is told no agent is available; the request leaves the engineers' list."),
    "llm_retry": ("Model endpoint retried", "low", "The model endpoint returned 429/5xx or dropped the connection, and the call was retried.",
                  "Retried after 2, 4 and 8 seconds (or the server's Retry-After)."),
    "no_agent": ("No engineer on duty", "low", "A customer needed a person but no engineer was signed in and Available.",
                 "The customer gets the helpline and complaint route; nothing is queued."),
    "no_guide": ("No answer in the guides", "low", "Retrieval found no guide that answers the question.",
                 "The assistant says so instead of guessing and offers an agent."),
    "guardrail_block": ("Blocked by a guard rail", "low", "A message was refused by the input guard (prompt injection, sensitive data request, off-topic).",
                        "A polite refusal; nothing is sent to the model."),
}
SEVERITIES = ["critical", "high", "medium", "low"]

SCHEMA = """CREATE TABLE IF NOT EXISTS errors (id INTEGER PRIMARY KEY, ts REAL, category TEXT, severity TEXT, source TEXT,
message TEXT, session TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS errors_ts ON errors(ts);"""


class ErrorLog:
    def __init__(self, state_dir):
        self.lock = Lock()
        self.db = sqlite3.connect(state_dir / "errors.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        (state_dir / "logs").mkdir(parents=True, exist_ok=True)
        self.file = logging.getLogger(f"helpdesk.errors.{state_dir}")   # one logger (and file) per state folder
        self.file.propagate = False
        if not self.file.handlers:
            handler = RotatingFileHandler(state_dir / "logs" / "errors.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            self.file.addHandler(handler)
            self.file.setLevel(logging.INFO)

    def add(self, category, message, *, source="", session="", detail=None, severity=None):
        from .safety import redact

        if category not in CATEGORIES:
            category = "request_failed"
        severity = severity or CATEGORIES[category][1]
        message = redact(str(message))[0][:500]
        row = {"ts": time.time(), "category": category, "severity": severity, "source": source, "message": message,
               "session": session or "", "detail": json.dumps(detail, default=str)[:2000] if detail else ""}
        with self.lock:
            cur = self.db.execute("INSERT INTO errors(ts, category, severity, source, message, session, detail) VALUES (?,?,?,?,?,?,?)",
                                  tuple(row.values()))
            self.db.commit()
            row["id"] = cur.lastrowid
        self.file.info(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(row["ts"])), **row}, default=str))
        return row

    def recent(self, limit=100, category=None):
        q = "SELECT * FROM errors" + (" WHERE category=?" if category else "") + " ORDER BY id DESC LIMIT ?"
        with self.lock:
            rows = self.db.execute(q, (category, limit) if category else (limit,)).fetchall()
        return [dict(r) | {"label": CATEGORIES.get(r["category"], (r["category"],))[0]} for r in rows]

    def summary(self, since=0):
        with self.lock:
            rows = self.db.execute("SELECT category, severity, COUNT(*) n, MAX(ts) last FROM errors WHERE ts>=? GROUP BY category, severity",
                                   (since,)).fetchall()
        by_cat = {}
        for r in rows:
            c = by_cat.setdefault(r["category"], {"count": 0, "last": 0})
            c["count"] += r["n"]
            c["last"] = max(c["last"], r["last"] or 0)
        sev = Counter()
        for r in rows:
            sev[r["severity"]] += r["n"]
        cats = [{"category": k, "label": lab, "severity": s, "meaning": m, "handling": h,
                 "count": by_cat.get(k, {}).get("count", 0), "last": by_cat.get(k, {}).get("last") or None}
                for k, (lab, s, m, h) in CATEGORIES.items()]
        return {"total": sum(sev.values()), "by_severity": {s: sev.get(s, 0) for s in SEVERITIES}, "categories": cats}


_log = None
_lock = Lock()


def error_log():
    global _log
    with _lock:
        if _log is None:
            from .config import settings

            _log = ErrorLog(settings.state_dir)
    return _log


def log_error(category, message, **kw):
    """Record one error. Never raises: logging must not break the request it describes."""
    try:
        return error_log().add(category, message, **kw)
    except Exception:
        return None


def classify_result(result):
    """The error category a finished chat answer belongs to, or None for a normal answer."""
    if result.get("handoff_reason") == "no_agent":
        return "no_agent"
    if result.get("refusal") == "no_guide":
        return "no_guide"
    if result.get("intent") == "refuse" and result.get("refusal") not in (None, "planner", "login_required", "small_talk"):
        return "guardrail_block"
    if any(str(f).startswith("stopped") for f in result.get("flags") or []):
        return "budget_stop"
    return None
