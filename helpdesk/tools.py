"""Tools the agent can call. Every tool validates its own arguments and returns a dict;
errors are raised as ToolError so the executor can record them and recover."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import re

from opentelemetry import trace

from .safety import sanitize_document

tracer = trace.get_tracer("banking-help-desk.tools")
_pool = ThreadPoolExecutor(max_workers=4)


class ToolError(Exception):
    pass


def _num(value, name, low=None, high=None):
    if isinstance(value, str):
        value = parse_amount(value)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ToolError(f"'{name}' must be a number") from None
    if (low is not None and value < low) or (high is not None and value > high):
        raise ToolError(f"'{name}'={value} is outside the allowed range [{low}, {high}]")
    return value


def parse_amount(text):
    """'5,00,000' -> 500000, '20 lakh' -> 2000000, '1.5 crore' -> 15000000, '50k' -> 50000."""
    t = str(text).lower().replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").strip()
    m = re.match(r"([\d.]+)\s*(lakh|lac|lakhs|crore|cr|k|thousand|million|m)?", t)
    if not m:
        raise ToolError(f"could not read amount '{text}'")
    value = float(m.group(1))
    mult = {"lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "crore": 1e7, "cr": 1e7, "k": 1e3, "thousand": 1e3, "million": 1e6, "m": 1e6}
    return value * mult.get(m.group(2), 1)


SERVICES = {   # what a customer may name -> (channel, journey) in the platform logs
    "online banking": ("netbanking", None), "netbanking": ("netbanking", None), "website": ("netbanking", None),
    "mobile app": ("mobile", None), "app": ("mobile", None), "upi": (None, "UPI"), "imps": (None, "IMPS"), "neft": (None, "NEFT"),
    "cards": (None, "Card payment"), "card payment": (None, "Card payment"), "bill payment": (None, "Bill payment"), "login": (None, "Login"),
    "otp": (None, "OTP"), "transfers": (None, None), "all": (None, None),
}
TIME = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b", re.I)


def parse_time(value, day, default):
    """'9:20', '3.40 pm', '15:45', '2026-11-20T15:45' -> datetime on the demo day; None/'now' -> default."""
    from datetime import datetime

    if not value or str(value).strip().lower() in ("now", "current", "today"):
        return default
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    m = TIME.search(text)
    if not m:
        raise ToolError(f"could not read the time '{value}'. Use HH:MM, e.g. 15:40")
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        raise ToolError(f"'{value}' is not a valid time")
    return datetime.fromisoformat(f"{day}T{h:02d}:{mi:02d}")


def log_excerpt(raw, size=220):
    """First line of a log event, safe to put in an answer: PII guard applied, and '[1234]' style
    process ids turned into '(1234)' so they cannot be mistaken for guide citations."""
    from .safety import mask_sensitive

    line = re.sub(r"\[(\d+)\]", r"(\1)", raw.split("\n")[0])
    return mask_sensitive(line)[:size]


def _mask_all(value):
    """Apply the engineer masking to every string in a tool result."""
    from .safety import mask_sensitive

    if isinstance(value, str):
        return mask_sensitive(value)
    if isinstance(value, dict):
        return {k: _mask_all(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_all(v) for v in value]
    return value


class Toolbox:
    def __init__(self, retriever, memory, settings, ops=None):
        self.ops = ops
        self.retriever = retriever
        self.corpus = retriever.corpus
        self.memory = memory
        self.settings = settings
        self.registry = {
            "search_guides": self.search_guides,
            "read_guide": self.read_guide,
            "browse_topic": self.browse_topic,
            "emi_calculator": self.emi_calculator,
            "deposit_calculator": self.deposit_calculator,
            "check_service_status": self.check_service_status,
            "connect_to_agent": self.connect_to_agent,
            "check_transaction": self.check_transaction,
            "analyze_incident": self.analyze_incident,
            "search_logs": self.search_logs,
            "account_summary": self.account_summary,
        }

    SPECS = [
        {"name": "search_guides", "args": {"query": "str", "topic": "str (optional)", "k": "int 1-6 (optional)"},
         "description": "Hybrid BM25+dense search with reranking over the bank help guides. Returns guide ids, titles and the best passage."},
        {"name": "read_guide", "args": {"guide_id": "str like g083"},
         "description": "Full text of one guide: the two action steps and what to check next."},
        {"name": "browse_topic", "args": {"topic": "str"}, "description": "List guide titles in one topic."},
        {"name": "emi_calculator", "args": {"principal": "number", "annual_rate": "percent", "months": "int"},
         "description": "Monthly instalment (EMI), total interest and total payable for a loan."},
        {"name": "deposit_calculator", "args": {"principal": "number", "annual_rate": "percent", "months": "int", "compounding": "times per year (4 default)"},
         "description": "Maturity value and interest of a fixed/term deposit."},
        {"name": "check_service_status", "args": {"service": "netbanking | mobile app | upi | imps | neft | cards | bill payment | login | otp | all",
                                                  "time": "HH:MM today, or 'now' (optional)", "date": "YYYY-MM-DD if the customer named a day (optional)"},
         "description": "Whether a bank service was disrupted at a time, from the live incident analysis of the platform logs. Customer-safe wording."},
        {"name": "check_transaction", "args": {"reference": "transaction reference like TXN-MB-7Q4X9K"},
         "description": "Status of one customer transaction traced across the app, gateway and payment logs: success, failed (debited or not), pending, duplicate, reversal."},
        {"name": "analyze_incident", "args": {"incident_id": "INC-01..INC-10 (optional)", "time": "HH:MM (optional)"}, "role": "engineer",
         "description": "SUPPORT ENGINEERS ONLY. Root-cause analysis correlating Netbanking, Mobile, ingress, Kubernetes, NAT, PostgreSQL and Redis logs."},
        {"name": "search_logs", "args": {"query": "text or regex", "incident_id": "INC-xx (optional)", "source": "file name (optional)", "limit": "int 1-20"},
         "role": "engineer", "description": "SUPPORT ENGINEERS ONLY. Search the raw logs of an incident across all seven formats."},
        {"name": "account_summary", "args": {}, "role": "signed_in_customer",
         "description": "SIGNED-IN CUSTOMERS ONLY. The customer's own accounts (masked numbers, balances) and recent transactions."},
        {"name": "connect_to_agent", "args": {"reason": "str", "summary": "str"},
         "description": "Hands this conversation to a human INB support agent, who replies in the same chat. Only for actions the customer asks the bank to take."},
    ]

    USER_TOOLS = ("check_transaction", "account_summary", "connect_to_agent")

    def specs(self, role="customer", signed_in=False):
        allowed = {"customer", "engineer"} if role == "engineer" else {"customer"} | ({"signed_in_customer"} if signed_in else set())
        return [s for s in self.SPECS if s.get("role", "customer") in allowed]

    def run(self, name, args, session_id=None, role="customer", user=None):
        if name not in self.registry:
            raise ToolError(f"unknown tool '{name}'")
        spec_role = next((s.get("role", "customer") for s in self.SPECS if s["name"] == name), "customer")
        if role != "engineer" and spec_role == "engineer":
            raise ToolError(f"{name} is only available to support engineers")
        if spec_role == "signed_in_customer" and (role != "customer" or not user):
            raise ToolError(f"{name} needs a signed-in customer")
        if name in self.USER_TOOLS:
            args = {**(args if isinstance(args, dict) else {}), "_role": role, "_user": user}
        if name == "search_guides":
            args = {**args, "audience": "engineer" if role == "engineer" else "customer"}
        if not isinstance(args, dict):
            raise ToolError("arguments must be a JSON object")
        with tracer.start_as_current_span(f"tool.{name}") as span:
            span.set_attribute("tool.name", name)
            span.set_attribute("tool.args", str(args)[:500])
            future = _pool.submit(self.registry[name], session_id=session_id, **{k: v for k, v in args.items() if k != "session_id"})
            try:
                result = future.result(timeout=self.settings.tool_timeout)
            except FutureTimeout:
                span.set_attribute("tool.error", "timeout")
                raise ToolError(f"{name} timed out after {self.settings.tool_timeout}s") from None
            except TypeError as error:
                span.set_attribute("tool.error", str(error))
                raise ToolError(f"bad arguments for {name}: {error}") from None
            if role == "engineer":
                result = _mask_all(result)
            span.set_attribute("tool.result", str(result)[:800])
            return result

    # ---- tools ----------------------------------------------------------------------------------
    def search_guides(self, query, topic=None, k=4, audience="customer", session_id=None):
        if not isinstance(query, str) or not query.strip():
            raise ToolError("'query' must be a non-empty string")
        k = int(_num(k, "k", 1, 6))
        hits = self.retriever.search(query[:300], k=k, topic=topic or None, audience=audience)
        for h in hits:
            h["chunk"], _ = sanitize_document(h["chunk"])
        return {"query": query, "hits": hits}

    def read_guide(self, guide_id, session_id=None):
        gid = str(guide_id).strip().lower()
        if re.fullmatch(r"\d{1,3}", gid):
            gid = f"g{int(gid):03d}"
        guide = self.corpus.guides.get(gid)
        if not guide:
            raise ToolError(f"no guide with id '{guide_id}'. Use an id returned by search_guides, e.g. g083")
        data = guide.public()
        clean, removed = [], []
        for sec in data["sections"]:
            text, dropped = sanitize_document(sec)
            clean.append(text)
            removed += dropped
        data["sections"] = clean
        if removed:
            data["sanitized"] = removed
        return data

    def browse_topic(self, topic, session_id=None):
        topics = self.corpus.topics
        match = next((t for t in topics if t.lower() == str(topic).lower()), None) or \
            next((t for t in topics if str(topic).lower() in t.lower()), None)
        if not match:
            raise ToolError(f"unknown topic '{topic}'. Topics: {', '.join(sorted(topics))}")
        return {"topic": match, "guides": [{"id": g, "title": self.corpus.guides[g].title} for g in topics[match]]}

    def emi_calculator(self, principal, annual_rate, months, session_id=None):
        p = _num(principal, "principal", 1000, 1e9)
        rate = _num(annual_rate, "annual_rate", 0, 60)
        n = int(_num(months, "months", 1, 480))
        r = rate / 1200
        emi = p / n if r == 0 else p * r * (1 + r) ** n / ((1 + r) ** n - 1)
        return {"principal": round(p, 2), "annual_rate": rate, "months": n, "emi": round(emi, 2),
                "total_interest": round(emi * n - p, 2), "total_payable": round(emi * n, 2)}

    def deposit_calculator(self, principal, annual_rate, months, compounding=4, session_id=None):
        p = _num(principal, "principal", 100, 1e9)
        rate = _num(annual_rate, "annual_rate", 0, 25)
        n = int(_num(months, "months", 1, 240))
        c = int(_num(compounding, "compounding", 1, 365))
        value = p * (1 + rate / 100 / c) ** (c * n / 12)
        return {"principal": round(p, 2), "annual_rate": rate, "months": n, "compounding": c,
                "maturity_value": round(value, 2), "interest": round(value - p, 2)}

    def _ops(self):
        if not self.ops or not self.ops.ids:
            raise ToolError("operations logs are not available")
        return self.ops

    def check_service_status(self, service="all", time=None, date=None, session_id=None):
        from datetime import datetime

        ops = self._ops()
        key = str(service or "all").lower().strip()
        match = next((s for s in SERVICES if s == key), None) or next((s for s in SERVICES if s in key or key in s), None)
        if not match:
            raise ToolError(f"unknown service '{service}'. Known: {', '.join(SERVICES)}")
        channel, journey = SERVICES[match]
        now = self.settings.now()
        day = str(date or "").strip()[:10] or now.date().isoformat()
        asked = "now" if (not time or str(time).strip().lower() in ("now", "current", "today")) and not date else "time" if time and str(time).lower() != "now" else "date"
        when = parse_time(time if asked == "time" else None, day, now) if asked != "date" else None
        recorded = day == ops.day()   # the incident records cover one day; any other day only has a live replay, if one runs
        if when is None:   # a whole day: every disruption on it
            active = (ops.status_on_day(channel) if recorded else []) + ops.live_on_day(day, channel)
            when = datetime.fromisoformat(f"{day}T00:00")
        else:
            active = (ops.status_at(when, channel) if recorded else []) + ops.live_at(when, channel)
        if journey:
            active = [a for a in active if any(journey in x for x in a["affected"])] or [a for a in active if not a["affected"]]
        if not recorded and not active:
            return {"service": match, "time": when.strftime("%Y-%m-%d %H:%M"), "day": day, "asked": asked,
                    "now": now.isoformat(timespec="minutes"),
                    "status": "operational", "incidents": [], "logged": False,
                    "note": f"No disruption is recorded for this service on {day}.", "source": "incident records"}
        status = "disrupted" if active else "operational"
        return {"service": match, "time": when.strftime("%Y-%m-%d %H:%M"), "day": day, "asked": asked, "now": now.isoformat(timespec="minutes"),
                "status": status, "logged": True,
                "incidents": [{"since": a["since"], "until": a["until"], "day": when.date().isoformat(), "affected": a["affected"],
                               "customer_message": a["customer_message"], "reference": a["id"]} for a in active],
                "note": active[0]["customer_message"] if active else "No disruption was recorded for this service at that time.",
                "source": "live incident analysis of platform logs"}

    def check_transaction(self, reference, session_id=None, _role="customer", _user=None):
        from .bank import featured_refs, owner_of
        from .incidents.engine import REF

        ref = str(reference or "").strip().upper()
        if not REF.fullmatch(ref):
            raise ToolError(f"'{reference}' is not a transaction reference. It looks like TXN-MB-7Q4X9K and is shown on the transaction details screen")
        if _role != "engineer":
            if not _user:
                raise ToolError("the customer must log in before a transaction can be checked")
            if owner_of(ref, featured_refs(self.ops)) != _user["id"]:
                # same answer as an unknown reference, so a customer cannot probe other people's transactions
                raise ToolError(f"no transaction {ref} was found on your accounts. Check the reference on the transaction details screen")
        t = self._ops().transaction(ref)
        if not t:
            raise ToolError(f"no transaction {ref} was found in the last 24 hours of logs. Check the reference on the transaction details screen")
        out = {k: t[k] for k in ("ref", "channel", "journey", "day", "time", "outcome", "debits", "amount", "summary")}
        out["reversal"] = bool(t["reversal"])
        if t["incident"]:
            out["incident"] = {"reference": t["incident"]["id"], "since": t["incident"]["window"]["start"][11:16],
                               "until": t["incident"]["window"]["end"][11:16], "customer_message": t["incident"]["customer_message"]}
        return out

    def account_summary(self, session_id=None, _role="customer", _user=None):
        from .bank import account_summary

        if not _user:
            raise ToolError("the customer must log in first")
        return account_summary(_user, self.ops)

    def analyze_incident(self, incident_id=None, time=None, session_id=None):
        from datetime import datetime

        ops = self._ops()
        if not incident_id:
            # an engineer investigates the incident logs: a bare time is on the day those logs cover
            log_day = ops.day() or self.settings.now().date().isoformat()
            now = self.settings.now()
            when = parse_time(time, log_day, now if now.date().isoformat() == log_day else datetime.fromisoformat(f"{log_day}T23:59"))
            active = ops.status_at(when)
            if not active:
                raise ToolError(f"no incident detected at {when:%H:%M}. Give an incident id (INC-01..INC-{len(ops.ids):02d}) or another time")
            incident_id = active[0]["id"]
        try:
            a = ops.analysis(str(incident_id).upper())
        except KeyError:
            raise ToolError(f"unknown incident '{incident_id}'. Known: {', '.join(ops.ids)}") from None
        top = a["hypotheses"][0]
        return {"incident": a["id"], "reported": a["reported"], "detected": {"start": a["detected"]["start"][11:16], "end": a["detected"]["end"][11:16]},
                "root_cause": a["root_cause"], "evidence": [{"signal": e["label"], "count": e["count"], "first_seen": e["first"],
                                                              "where": ", ".join(e["components"]), "example": log_excerpt(e["samples"][0]["raw"])}
                                                             for e in top["evidence"][:5]],
                "alternatives": [{"label": h["label"], "confidence": h["confidence"]} for h in a["hypotheses"][1:3]],
                "affected": [f"{r['channel']} {r['journey']}" for r in a["affected"]][:8], "customer_message": a["customer_message"],
                "events_correlated": a["parse"]["events"]}

    def search_logs(self, query, incident_id=None, source=None, limit=8, session_id=None):
        from .incidents.parsers import parse_bundle

        ops = self._ops()
        if not str(query or "").strip():
            raise ToolError("'query' must be non-empty")
        limit = int(_num(limit, "limit", 1, 20))
        try:
            pattern = re.compile(str(query), re.I)
        except re.error:
            pattern = re.compile(re.escape(str(query)), re.I)
        ids = [str(incident_id).upper()] if incident_id else ops.ids
        hits = []
        for i in ids:
            if i not in ops.ids:
                raise ToolError(f"unknown incident '{incident_id}'")
            events, _ = parse_bundle(ops.folder / i)
            for e in events:
                if (not source or source in e["source"]) and pattern.search(e["raw"]):
                    hits.append({"incident": i, "source": e["source"], "ts": e["ts"].strftime("%H:%M:%S"), "level": e["level"], "line": log_excerpt(e["raw"], 240)})
                    if len(hits) >= limit:
                        return {"query": query, "hits": hits, "truncated": True}
        return {"query": query, "hits": hits, "truncated": False}

    def connect_to_agent(self, reason="customer request", summary="", incident=None, session_id=None, _user=None, **_):
        if not str(summary).strip():
            raise ToolError("'summary' must describe what the customer needs")
        customer = (_user or {}).get("id", "")
        incident = str(incident).upper() if incident and re.fullmatch(r"INC-\d{2}", str(incident), re.I) else ""
        if not self.memory.agent_available():
            # nobody is on duty: don't leave the customer waiting for a reply that will not come
            return {"handoff": None, "unavailable": True, "note": "No support agent is available right now. Nothing has been done."}
        handoff = self.memory.create_handoff(session_id, str(reason)[:60], str(summary)[:400], customer, incident)
        return {"handoff": handoff, "note": "A human support agent will read this conversation and reply in the chat. Nothing has been done yet."}
