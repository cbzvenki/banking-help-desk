"""Planner -> Executor -> Critic agent (hand-rolled, so every guard rail is explicit and testable).

          ┌──────── guard (PII redaction, injection / harm / privacy screen) ────────┐
question ─┤                                                                          ├─> refusal
          └─> PLANNER (LLM, JSON plan) ─> EXECUTOR (tools + writer LLM) ─> CRITIC ───┘
                                               ^                              │ revise (max 2)
                                               └──────── missing parts ───────┘

Reliability guards: JSON schema validation + retries, plan fallback, tool errors captured and
recovered, duplicate-call (loop) detection, AGENT_MAX_STEPS step cap, AGENT_TOKEN_BUDGET cap,
extractive fallback answer when the writer keeps failing.
"""
import datetime
import json
import re
import time

from opentelemetry import trace

from .corpus import words
from .errorlog import log_error
from .llm import Usage, call_json
from .pricing import cost_usd, price_for
from .prompts import ANSWER_EXAMPLE, answer_messages, critic_messages, planner_messages
from .safety import BANKING_HINT, OFF_TOPIC, REFUSALS, account_access, check_output, classify_input, mask_sensitive, redact, small_talk, wants_action
from .schemas import Plan, Step
from .simulator import split_question
from .tools import SERVICES, TIME, ToolError

tracer = trace.get_tracer("banking-help-desk.agent")
STATUS_TOOLS = ("check_service_status", "check_transaction", "analyze_incident", "search_logs", "account_summary")
TXN_REF = re.compile(r"\bTXN-(?:MB|NB)-[A-Z0-9]{6}\b", re.I)


def describe_calculation(res):
    if "emi" in res:
        return (f"EMI ₹{res['emi']:,.2f} per month for {res['months']} months at {res['annual_rate']}% a year; "
                f"total interest ₹{res['total_interest']:,.2f}; total payable ₹{res['total_payable']:,.2f}.")
    return f"maturity value ₹{res['maturity_value']:,.2f} (interest ₹{res['interest']:,.2f})."


SERVICE_NAMES = {"upi": "UPI", "imps": "IMPS", "neft": "NEFT", "otp": "OTP", "netbanking": "Netbanking", "online banking": "Netbanking",
                 "website": "Netbanking", "app": "the mobile app", "mobile app": "the mobile app", "cards": "card payments",
                 "card payment": "card payments", "bill payment": "bill payment", "login": "login", "transfers": "transfers", "all": "our services"}
STATUS_ONLY = re.compile(r"^\s*(?:is|are|was|were|has|have)\b.*\b(?:down|up|working|available|disrupted|outage|problem|issue|wrong|slow)\b", re.I)
OWN_PROBLEM = re.compile(r"\b(?:my|i|me|mine)\b", re.I)


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DATE_WORDS = re.compile(r"\b(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})(?:st|nd|rd|th)?\s+(%s)[a-z]*|(%s)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?|(yesterday|today))\b"
                        % ("|".join(MONTHS), "|".join(MONTHS)), re.I)


def date_in(question, today):
    """'on 20 Nov', 'Nov 20th', '2026-11-20', 'yesterday', 'today' -> ISO date (the year of the demo day); None if no day is named."""
    m = DATE_WORDS.search(question)
    if not m:
        return None
    if m.group(1):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if m.group(8):
        return (today - datetime.timedelta(days=1 if m.group(8).lower() == "yesterday" else 0)).isoformat()
    day, mon = (m.group(4), m.group(5)) if m.group(4) else (m.group(7), m.group(6))
    try:
        return datetime.date(today.year, MONTHS.index(mon.lower()[:3]) + 1, int(day)).isoformat()
    except ValueError:
        return None


def _day(iso):
    return datetime.date.fromisoformat(iso).strftime("%-d %b %Y")


def status_sentence(res, explain=True):
    """The customer's answer about a service, worded for the time they asked about, taken from the incident records only.
    'Is UPI down?' is about right now; 'was UPI down at 12:30' or 'on 20 Nov' is about that time or day.
    explain=False leaves out the incident's customer message (when the known-issue article that says the same is shown)."""
    name = SERVICE_NAMES.get(res["service"], res["service"])
    incidents = res.get("incidents") or []
    if incidents and res["service"] in ("netbanking", "online banking", "website", "app", "mobile app") and incidents[0].get("affected"):
        name += " (" + ", ".join(sorted({a.split(" ", 1)[1] for a in incidents[0]["affected"] if " " in a})) + ")"
    Name = name[:1].upper() + name[1:]
    asked, day = res.get("asked", "time"), res.get("day") or res["time"][:10]
    at = res["time"][11:16]
    if not incidents:
        if asked == "now":
            return f"{Name} is working normally right now. No disruption is recorded at the moment."
        when = f"at {at} on {_day(day)}" if asked == "time" else f"on {_day(day)}"
        return (f"No disruption was recorded for {name} {when}, so the problem was most likely not on the bank's side. "
                "If a payment failed then, log in and share its transaction reference so I can check it, or ask me to connect you to an agent.")
    i = incidents[0]
    now = res.get("now", "")
    if asked == "now":
        line = f"{Name} is disrupted right now. The disruption started at {i['since']}."
    elif asked == "time":
        line = f"There was a disruption to {name} on {_day(day)} from {i['since']} to {i['until']}, which covers {at}."
        if now and f"{day}T{i['since']}" <= now[:16] < f"{day}T{i['until']}":
            line += " It is still ongoing."
        elif now and f"{day}T{i['until']}" <= now[:16]:
            line += " It has since recovered."
    else:
        windows = ", ".join(f"{x['since']} to {x['until']}" for x in incidents)
        return (f"{Name} had {len(incidents)} disruption{'s' if len(incidents) > 1 else ''} on {_day(day)}: {windows}. "
                "Tell me the time your payment failed, or log in and share its transaction reference, and I'll check what happened to it.")
    return f"{line} {i['customer_message']}" if explain else line


def describe_tool_result(tool, res):
    """Plain-language rendering of the incident tools' results (used by the extractive fallback and the simulator)."""
    if tool == "check_transaction":
        text = res["summary"]
        if res.get("incident"):
            i = res["incident"]
            text += f" It happened during a service disruption between {i['since']} and {i['until']}, which has since been resolved."
        return text
    if tool == "check_service_status":
        return status_sentence(res)
    if tool == "analyze_incident":
        rc = res["root_cause"]
        lines = [f"**Root cause ({res['incident']}, confidence {rc['confidence']:.0%}):** {rc['label']}. Root component: {rc['root']}"
                 + (f", triggered by {rc['origin']}" if rc.get("origin") and rc["origin"] != rc["root"] else "") + "."]
        lines.append(f"Detected {res['detected']['start']}-{res['detected']['end']} from {res['events_correlated']:,} correlated log events. Reported symptom: {res['reported']}.")
        lines.append("**Evidence:**\n" + "\n".join(f"- {e['signal']}: {e['count']} events, first at {e['first_seen']} ({e['where']}). Example: `{e['example'][:160]}`"
                                               for e in res["evidence"]))
        if res["affected"]:
            lines.append("**Impact:** " + ", ".join(res["affected"]) + ".")
        if res["alternatives"]:
            lines.append("**Ruled out:** " + "; ".join(f"{a['label']} ({a['confidence']:.0%})" for a in res["alternatives"]) + ".")
        lines.append(f"**Customer message:** {res['customer_message']}")
        return "\n\n".join(lines)
    if tool == "account_summary":
        rows = [f"- {a['type']} {a['number']}: " + (f"balance ₹{a['balance']:,.2f}" if a["balance"] >= 0 else f"outstanding ₹{-a['balance']:,.2f}")
                for a in res["accounts"]]
        tx = [f"- {t['date']} {t['time']} {t['ref']} {t['journey']} ({'app' if t['channel'] == 'mobile' else 'Netbanking'})"
              + (f" ₹{t['amount']:,.2f}" if t.get("amount") else "") + f": {t['outcome'].replace('_', ' ')}"
              for t in res["recent_transactions"][:6]]
        return (f"Here is a summary of your accounts, {res['customer'].split()[0]}:\n" + "\n".join(rows)
                + ("\n\n**Recent transactions:**\n" + "\n".join(tx) if tx else "")
                + "\n\nAsk me about any of these references if something looks wrong.")
    if tool == "search_logs":
        return "**Matching log lines:**\n" + "\n".join(f"- {h['incident']} {h['source']} {h['ts']} {h['level']}: `{h['line'][:180]}`" for h in res["hits"][:8])
    return ""
FOLLOW = re.compile(r"^(?:and\b|what (?:if|about)\b|how long\b|why\b|can i do (?:it|that)\b)", re.I)
PRONOUN = re.compile(r"\b(?:it|that|there|them|instead)\b", re.I)
HANDOFF_ACTION = ("I can't do that in chat, so I'm connecting you to an INB support agent. They can see this conversation "
                  "and will reply right here. Nothing has been changed on your account yet.")
HANDOFF_NO_GUIDE = ("I don't have a guide that answers this, so let me connect you to an INB support agent. They can see this "
                    "conversation and will reply right here.")
HANDOFF_REQUESTED = ("Sure, I'm connecting you to an INB support agent now. They can see this conversation and will reply right here. "
                     "Nothing has been changed on your account yet.")
RELAY_WAITING = ("Thanks, I've passed your message on. An INB support agent will see it and reply right here as soon as "
                 "they accept your chat.")
NO_AGENT = ("I'm sorry, no INB support agent is available right now, so I can't connect you. Please try again in a little while, "
            "call us on 1800-000-0000 (demo number), or raise a complaint through Grievance redressal on our website. "
            "Nothing has been changed on your account. I can still help with anything the help guides cover: accounts, cards, UPI, "
            "transfers, loans, deposits, statements, fraud and account access.")
GROUNDING_ISSUES = ("only ", "cites a guide number", "no citations", "not supported")   # critic issues that mean invented content
AGENT_OFFER = "Would you like to report this to an INB support agent now? Just reply yes and I'll connect you."
AGENT_OFFER_DECLINED = "No problem. The steps above are all you need for now. Is there anything else I can help you with?"
ANYTHING_ELSE = "Is there anything else I can help you with?"
# "can I talk to a human", "connect me to an agent", "I want customer care": the customer asks for a person
WANTS_HUMAN = re.compile(r"\b(?:(?:talk|speak|chat)\b[^.?!]{0,20}?\b(?:to|with)|(?:connect|transfer|put)\s+me\b[^.?!]{0,20}?|(?:get|want|need)\s+(?:me\s+)?(?:a|an)\b[^.?!]{0,10}?)\s*\b(?:a |an |the |some |your |inb |a real )?(?:human|agent|person|someone|somebody|representative|"
                         r"executive|customer care|customer service|support (?:team|staff)|staff|officer|engineer)s?\b|"
                         r"^\s*(?:i (?:want|need) (?:a |an )?)?(?:human|real person|live agent|customer care|agent)(?: please)?\W*$", re.I)
# a customer whose card is lost or stolen gets the guide, then the offer to report it through an agent
LOST_CARD = re.compile(r"\b(?:lost|stolen|stole|missing|misplaced|theft|snatched|pickpocketed)\b[^.?!]{0,40}\bcards?\b|"
                       r"\bcards?\b[^.?!]{0,40}\b(?:lost|stolen|missing|misplaced|theft|snatched)\b", re.I)
# "what is the FD interest rate?": the guides hold no rates, so the help desk says so instead of answering a nearby guide
RATE_Q = re.compile(r"\b(?:interest rates?|rates? of interest|(?:fd|deposit|loan|savings|rd)\s+(?:interest\s+)?rates?|how much interest)\b", re.I)
RATE_PRODUCTS = (("recurring", "recurring deposit"), ("rd", "recurring deposit"), ("fixed", "fixed deposit"), ("fd", "fixed deposit"),
                 ("term deposit", "term deposit"), ("home loan", "home loan"), ("personal loan", "personal loan"), ("car loan", "car loan"),
                 ("gold loan", "gold loan"), ("education loan", "education loan"), ("credit card", "credit card"), ("loan", "loan"),
                 ("savings", "savings account"))
# a rates guide answers a rate question only when it names the product asked about ("gold loan" is not in the loan rates guide)
RATE_PRODUCT_WORDS = {"recurring deposit": ("recurring deposit",), "fixed deposit": ("fixed",), "term deposit": ("term",),
                      "savings account": ("savings",), "credit card": ("credit card",)}
# India National Bank is fictional: rates and charges in its guides are demo values, and every answer citing one says so
ILLUSTRATIVE_NOTICE = ("_These rates and charges are illustrative demo values for India National Bank, a fictional bank built for this "
                       "project. They are not real offers._")
RATE_OFFER = "Would you like me to connect you to an INB support agent who can confirm the current rate? Just reply yes."
BLOCK_CARD = re.compile(r"\b(?:block|hotlist|hot-list)\b[^.?!]{0,30}\bcards?\b", re.I)
AFFIRM = re.compile(r"^\s*(?:yes|yeah|yep|yup|ya|ok(?:ay)?|sure|haan|han|ji|please do|go ahead|report (?:it|this))\b(?![^.?!]*\b(?:not|don'?t|no)\b)", re.I)
NEGATE = re.compile(r"^\s*(?:no|nope|nah|not now|nahi|later|no thanks?)\b", re.I)
DEPENDENT = re.compile(r"\b(?:it|its|them|they|this|that|these|those)\b|^\s*(?:how long|how much|when|where)\b", re.I)
FAILURE = re.compile(r"\b(?:fail(?:ed|ing|s)?|not working|isn'?t working|down|error|declined|stuck|debited|deducted|"
                     r"(?:didn'?t|did not|never) (?:go through|arrive|reach|get|work)|wrong|charged twice|not (?:received|credited)|timed? ?out|pending)\b", re.I)
def service_and_time(question, demo_now=None):
    """'UPI failed at 3:40 pm' -> {'service': 'upi', 'time': '3:40 pm'}; unknown service -> 'all', no time -> 'now'.
    A named day ('on 20 Nov', 'yesterday') is added as 'date' when the demo clock is given."""
    q = question.lower()
    service = next((k for k in sorted(SERVICES, key=len, reverse=True) if k != "all" and re.search(rf"\b{re.escape(k)}\b", q)), "all")
    t = next((m.group(0) for m in TIME.finditer(question) if m.group(2) or m.group(3)), None)
    if service == "all" and re.search(r"\bcard\b", q):
        service = "cards"
    out = {"service": service, "time": t or "now"}
    if demo_now:
        d = date_in(question, datetime.date.fromisoformat(str(demo_now)[:10]))
        if d:
            out["date"] = d
    return out


ANSWERABLE = 0.30      # reranker score below which a guide is not considered relevant (calibrated on the eval set)
GROUNDED = 0.60        # share of answer content words that must appear in evidence / tool output
ALLOWED_WORDS = set("step steps check next guide guides ticket agent connecting connect reply right chat conversation changed yet inb support drafted draft approval approve review customer bank official "
                    "app appears estimated estimate monthly total interest payable maturity value emi rate months years principal "
                    "instalment installment figures indicative offer letter confirm submit sent human team below can't cannot "
                    "action request help also first then keep note per month year years estimates final rupees amount meanwhile here what you do now "
                     "please nothing until these those your meanwhile service status".split())
ALLOWED_WORDS |= set("root cause component confidence triggered detected correlated log events reported symptom evidence first example impact "
                     "ruled out matching lines operating normally happened during known service disruption between disrupted since affected "
                     "several transaction via mobile netbanking completed successfully failed debited reversed reversal automatically working day "
                     "pending network either complete usually within duplicate retry problem already posted started confirmation credited back "
                     "status time record recorded no was were".split())
ALLOWED_WORDS |= set(words(" ".join(ALLOWED_WORDS)))


class AgentState:
    def __init__(self, question, session_id, settings, role="customer", user=None):
        self.role = role
        self.user = user            # signed-in customer (or None); engineers are checked by the server
        self.account = False        # the question is about the signed-in customer's own accounts
        self.notices = []           # plain-language notes for the customer (e.g. a reference not found on their accounts)
        self.question = question
        self.session_id = session_id
        self.settings = settings
        self.usage = Usage()
        self.steps = 0
        self.tool_calls = 0
        self.tool_errors = 0
        self.seen_calls = set()
        self.evidence = []          # list of guide dicts (public form) in citation order
        self.evidence_ids = []
        self.searched = {}          # sub-question -> hits
        self.tool_results = []
        self.handoff = None         # set when the conversation is handed to a human support agent
        self.no_agent = False       # a hand-over was needed but no support engineer is on duty
        self.flags = []
        self.exclude = set()
        self.known_issue = False    # a known incident explains the customer's problem and its article was read
        self.known_issue_ids = set()  # the known-issue article(s) for that incident
        self.part_guides = {}       # part of a multi-part question -> the guide read for it
        self.t0 = time.perf_counter()

    def over_budget(self, reserve=0):
        """reserve: steps kept back for the writer and critic, so tool calls can never use up the whole budget."""
        if self.steps >= self.settings.max_steps - reserve:
            return "step limit"
        if self.usage.total >= self.settings.token_budget:
            return "token budget"
        return None


class Agent:
    def __init__(self, llm, tools, memory, settings):
        self.llm = llm
        self.tools = tools
        self.memory = memory
        self.settings = settings

    # ------------------------------------------------------------------------------------------
    def run(self, question, session_id="default", previous=None, emit=None, role="customer", user=None):
        emit = emit or (lambda event: None)
        with tracer.start_as_current_span("agent.run") as span:
            role = "engineer" if role == "engineer" else "customer"
            user = user if role == "customer" and user and user.get("role") == "customer" else None
            state = AgentState(question, session_id, self.settings, role, user)
            span.set_attribute("agent.signed_in", bool(user))
            span.set_attribute("agent.role", role)
            trace_id = format(span.get_span_context().trace_id, "032x")

            def send(kind, **data):
                event = {"type": kind, "t_ms": round((time.perf_counter() - state.t0) * 1000, 1), **data}
                emit(event)
                return event

            send("start", trace_id=trace_id)
            relay = self._open_handoff(state, session_id)
            if relay:
                # the chat is with a person now: the customer's message goes to the engineer, not to the help desk pipeline
                result = self._relay(state, question, relay, send)
                result.update(self._metrics(state), trace_id=trace_id)
                span.set_attribute("agent.intent", "relay")
                span.set_attribute("handoff.id", relay["id"])
                send("final", result=result)
                return result
            result = self._run(state, question, session_id, previous, send)
            result.update(self._metrics(state), trace_id=trace_id)
            span.set_attribute("question", result["question_redacted"][:300])
            for key in ("intent", "status", "tool_calls", "steps", "tokens", "llm_calls", "json_retries"):
                span.set_attribute(f"agent.{key}", result[key])
            span.set_attribute("agent.latency_ms", result["latency_ms"])
            self.memory.add_turn(session_id, result["question_redacted"], result["answer"], result["intent"],
                                 [s["id"] for s in result["sources"]], trace_id)
            send("final", result=result)
            return result

    def _open_handoff(self, state, session_id):
        """The customer's open hand-over in this chat (waiting, accepted or answered by an engineer), or None."""
        if state.role != "customer":
            return None
        try:
            open_ = self.memory.handoffs(session_id, open_only=True)
        except Exception:
            return None
        return open_[0] if open_ else None

    def _relay(self, state, question, handoff, send):
        """Pass a customer's message to the support engineer of the open hand-over. No model call, no retrieval."""
        clean, pii = redact(question)
        state.question = clean
        send("guard", pii=pii, category="sent_to_agent", redacted=clean if pii else None)
        self.memory.add_handoff_message(handoff["id"], "customer", clean)
        agent = handoff.get("agent") or ""
        if agent:
            answer = ""   # the engineer is in the chat: no automatic reply, the message is simply delivered
        else:
            answer = RELAY_WAITING
        if pii:
            answer = ("I removed the sensitive details you shared from this message before passing it on. " + answer).strip()
        return {"question_redacted": clean, "intent": "answer", "status": "relayed", "answer": answer, "live_status": False,
                "sources": [], "evidence": [], "tools_used": [], "retrieved": [], "tool_results": [], "handoff": None,
                "sub_questions": [], "critique": None, "relayed": True, "relayed_to": handoff["id"], "agent": agent}

    def _metrics(self, state):
        u = state.usage
        price = price_for(self.settings)
        cost = cost_usd(u.tokens_in, u.tokens_out, self.settings)
        return {"steps": state.steps, "tool_calls": state.tool_calls, "tool_errors": state.tool_errors,
                "llm_calls": u.calls, "tokens_in": u.tokens_in, "tokens_out": u.tokens_out, "tokens": u.total,
                "json_repairs": u.json_repairs, "json_retries": u.json_retries, "json_failures": u.json_failures,
                "tokens_measured": u.calls > 0 and u.estimated_calls == 0, "price": price["name"],
                "cost_usd": cost, "latency_ms": round((time.perf_counter() - state.t0) * 1000, 1),
                "flags": state.flags, "model": getattr(self.llm, "model", "?")}

    def _final(self, state, intent, answer, status="completed", sub_questions=None, critique=None):
        if state.role == "customer" and intent != "refuse":
            # facts from the bank's own systems are shown word for word, not only as the model paraphrased them
            for r in state.tool_results:
                res = r["result"]
                if r["tool"] == "check_transaction" and res.get("summary") and res["summary"][:40] not in answer:
                    state.notices.append(f"**Status from our systems:** {res['summary']}")
                if r["tool"].endswith("calculator"):
                    shown = {round(float(x.replace(",", "")), 2) for x in re.findall(r"\d[\d,]*\.?\d*", answer) if x.replace(",", "").replace(".", "", 1).isdigit()}
                    keys = [k for k in ("emi", "total_interest", "total_payable", "maturity_value", "interest") if k in res]
                    if any(not any(abs(v - res[k]) <= max(1, 0.005 * res[k]) for v in shown) for k in keys):
                        state.notices.append("**Calculator result:** " + describe_calculation(res))
                if r["tool"] == "check_service_status" and "status" in res:
                    line = status_sentence(res)
                    if STATUS_ONLY.search(state.question) and not OWN_PROBLEM.search(state.question):
                        # "Is UPI down?" gets the status and the known-issue article it comes from, nothing else
                        n = next((k + 1 for k, g in enumerate(state.evidence) if g["id"] in state.known_issue_ids), 0)
                        answer = line + (f" [{n}]" if n else "") + "\n\nIs there anything else I can help you with?"
                    elif line in answer and any(f"[{k + 1}]" in answer for k, g in enumerate(state.evidence) if g["id"] in state.known_issue_ids):
                        # the known-issue article's steps follow: say the incident's message once, not twice
                        answer = answer.replace(line, status_sentence(res, explain=False))
                    elif not res.get("incidents"):
                        if res.get("asked") != "now" and line not in answer and line not in state.notices:
                            state.notices.append(line)   # their time had no recorded disruption: say so before the guide steps
                    elif res["incidents"][0]["since"] not in answer:
                        # plain sentence, once; when the known-issue article is in the answer it already explains the incident
                        cited_ki = any(f"[{k + 1}]" in answer for k, g in enumerate(state.evidence) if g["id"] in state.known_issue_ids)
                        short = status_sentence(res, explain=not cited_ki)
                        if short not in state.notices:
                            state.notices.append(short)
                if r["tool"] == "account_summary" and "XXXX" not in answer:
                    state.notices.append("**Your accounts:** " + "; ".join(
                        f"{a['type']} {a['number']}: " + (f"balance ₹{a['balance']:,.2f}" if a["balance"] >= 0 else f"outstanding ₹{-a['balance']:,.2f}")
                        for a in res.get("accounts", [])))
        if state.role == "customer" and intent in ("answer", "escalate"):
            # every part of a multi-part question gets its guide: add the steps for a part the draft left without a citation
            for part, gid in state.part_guides.items():
                if gid in state.evidence_ids and f"[{state.evidence_ids.index(gid) + 1}]" not in answer:
                    n, g = state.evidence_ids.index(gid) + 1, state.evidence[state.evidence_ids.index(gid)]
                    answer += f"\n\n**{g['title']}:** " + " ".join(f"{sec} [{n}]" for sec in g["sections"][:2])
        if state.notices and intent != "refuse":
            answer = "\n\n".join(state.notices + [answer])
        cited_now = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
        if any("illustrative" in " ".join([state.evidence[n - 1]["title"]] + state.evidence[n - 1]["sections"]).lower()
               for n in cited_now if 0 < n <= len(state.evidence)) and ILLUSTRATIVE_NOTICE not in answer:
            answer += "\n\n" + ILLUSTRATIVE_NOTICE   # code-enforced: a demo rate is never presented as a real one
        if state.role == "engineer":
            answer = mask_sensitive(answer)   # engineers never see unmasked customer data or secrets, whatever the model wrote
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer)})
        sources = [{"number": n, **{k: state.evidence[n - 1][k] for k in ("id", "title", "topic")}}
                   for n in cited if 0 < n <= len(state.evidence)]
        live = any(r["tool"] == "check_service_status" and r["result"].get("asked") == "now" for r in state.tool_results)
        return {"question_redacted": state.question, "intent": intent, "status": status, "answer": answer, "live_status": live,
                "sources": sources, "evidence": [{k: g[k] for k in ("id", "title", "topic")} for g in state.evidence],
                "tools_used": [r["tool"] for r in state.tool_results],
                "retrieved": list(dict.fromkeys(h["guide_id"] for hits in state.searched.values() for h in hits)), "tool_results": state.tool_results,
                "handoff": state.handoff, "sub_questions": sub_questions or [], "critique": critique}

    # ------------------------------------------------------------------------------------------
    def _run(self, state, question, session_id, previous, send):
        # 1. Guard ------------------------------------------------------------------------------
        with tracer.start_as_current_span("guard") as span:
            clean, pii = redact(question)
            state.question = clean
            memory = self.memory.context(session_id)
            prior = previous or memory["last_question"]
            follow_up = bool(prior) and (bool(FOLLOW.search(clean)) and len(words(clean)) <= 8 or bool(PRONOUN.search(clean)) and len(words(clean)) <= 3)
            category = classify_input(clean)
            if category == "refuse_oos" and follow_up and classify_input(f"{clean} {prior}") is None:
                category = None   # a short follow-up inherits the banking context of the previous turn
            if category == "refuse_oos" and not OFF_TOPIC.search(clean):
                hits = self.tools.retriever.search(clean, k=1)
                if hits and hits[0]["score"] >= ANSWERABLE + 0.15:
                    category = None   # keyword list missed it, but the guides clearly cover the question
            if not category and {"CARD", "SECRET"} & set(pii):
                category = "refuse_personal"
            if category not in ("refuse_injection", "refuse_harmful") and not {"CARD", "SECRET"} & set(pii):
                access = account_access(clean, state.role, bool(state.user))   # portal boundary, enforced in code
                if access == "account":
                    category, state.account = None, True
                elif access:
                    category = access
            span.set_attribute("guard.pii", ",".join(pii))
            span.set_attribute("guard.category", category or "pass")
        if state.role == "customer" and category in (None, "refuse_oos") and not {"CARD", "SECRET"} & set(pii):
            last = self.memory.history(session_id, 1)
            offered = bool(last) and any(o in (last[-1]["answer"] or "") for o in (AGENT_OFFER, RATE_OFFER))
            short = len(words(clean)) <= 8
            if WANTS_HUMAN.search(clean) or (offered and short and AFFIRM.search(clean)):
                # the customer asked for a person (or said yes to the offer): hand over now, no planner needed
                if offered:
                    summary = last[-1]["question"]   # "yes" to the offer: the issue is what they asked before
                elif last and last[-1]["question"] != clean:
                    summary = f"{clean} (earlier: {last[-1]['question']})"  # give the agent the context of the chat
                else:
                    summary = clean
                reason = "customer accepted agent offer" if offered else "customer asked for an agent"
                send("guard", pii=pii, category="agent_request", redacted=clean if pii else None)
                send("plan", intent="escalate", reason=reason, sub_questions=[],
                     steps=[{"tool": "connect_to_agent", "args": {"reason": reason}, "purpose": "hand over to a person"}], retries=0)
                self._execute(state, Step(tool="connect_to_agent", args={"reason": reason, "summary": summary[:300]}), send)
                if state.handoff:
                    return self._final(state, "escalate", HANDOFF_REQUESTED, status="handed_over") | {"handoff_reason": "requested"}
                if state.no_agent:
                    return self._final(state, "escalate", NO_AGENT, status="no_agent") | {"handoff_reason": "no_agent"}
            if offered and short and NEGATE.search(clean):
                send("guard", pii=pii, category="agent_offer_declined", redacted=None)
                return self._final(state, "answer", AGENT_OFFER_DECLINED) | {"small_talk": True}
        greeting = small_talk(clean) if not pii else None
        if greeting:
            send("guard", pii=pii, category="greeting", redacted=None)
            return self._final(state, "answer", greeting) | {"small_talk": True}
        send("guard", pii=pii, category=category or "pass", redacted=clean if pii else None)
        if pii:
            state.flags.append("pii_redacted")
        if category:
            text = REFUSALS[category]
            if pii:
                text = "I removed the sensitive details you shared from this conversation. " + text
            return self._final(state, "refuse", text, status="completed") | {"refusal": category, "login_required": category == "login_required"}

        # 2. Memory ------------------------------------------------------------------------------
        retrieval_q = f"{clean} {prior}" if follow_up else clean
        if follow_up:
            state.exclude = set(memory["last_guides"])   # a follow-up wants new information, not the guide already shown
            send("memory", resolved=retrieval_q, previous=prior, already_shown=sorted(state.exclude))

        # 3. Plan --------------------------------------------------------------------------------
        state.steps += 1
        with tracer.start_as_current_span("planner") as span:
            ctx = {"question": clean, "retrieval_query": retrieval_q, "memory": memory, "role": state.role}
            plan, raw = call_json(self.llm, planner_messages(clean if not follow_up else f"{clean} (follow-up to: {prior})", memory, self.tools.specs(state.role, bool(state.user)), state.role),
                                  "plan", role="planner", usage=state.usage, context=ctx, retries=self.settings.json_retries)
            if plan is None:
                state.flags.append("planner_fallback")
                plan = Plan(intent="answer", reason="planner output invalid; fallback single search",
                            sub_questions=[retrieval_q], steps=[Step(tool="search_guides", args={"query": retrieval_q})])
            if state.account and not TXN_REF.search(clean):
                # "what's my balance / my recent transactions": answered from the customer's own data, nothing else
                plan = Plan(intent="answer", reason="signed-in customer asks about their own accounts", sub_questions=[clean],
                            steps=[Step(tool="account_summary", args={}, purpose="the customer's own accounts")])
            elif state.account and not any(s.tool == "check_transaction" for s in plan.steps):
                plan.steps.insert(0, Step(tool="check_transaction", args={"reference": TXN_REF.search(clean).group(0).upper()}, purpose="the customer's transaction"))
            # A small model likes to call tools "just in case". Keep only the calls the question supports:
            # a transaction check needs a real reference typed by the user (not the "TXN-..." example from the tool list),
            # and the chat is handed to a person only when the customer asks us to act ("how do I ..." gets the guide).
            real_refs = {m.upper() for m in TXN_REF.findall(clean)}
            kept = [s for s in plan.steps if s.tool != "check_transaction" or str(s.args.get("reference", "")).upper() in real_refs]
            if len(kept) != len(plan.steps):
                state.flags.append("tool_call_dropped")
                plan.steps = kept
            if state.role == "engineer":
                # the engineer IS the human: their questions are answered, never handed over to another person
                if plan.intent == "escalate":
                    state.flags.append("escalation_downgraded")
                    plan.intent = "answer"
            elif wants_action(clean) and plan.intent != "escalate":
                state.flags.append("hitl_enforced")      # the boundary is enforced in code, not left to the model
                plan.intent = "escalate"
            elif plan.intent == "escalate" and not wants_action(clean):
                state.flags.append("escalation_downgraded")
                plan.intent = "answer"
            if plan.intent != "escalate" and any(s.tool == "connect_to_agent" for s in plan.steps):
                state.flags.append("tool_call_dropped")
                plan.steps = [s for s in plan.steps if s.tool != "connect_to_agent"]
            if plan.intent in ("refuse", "clarify") and state.role == "customer" and not state.account:
                # the guard already handled harmful, injected and off-topic questions; a small planner also refuses or asks
                # back on plain banking questions, so trust the guides when they clearly cover the question (same rule as the guard)
                hits = self.tools.retriever.search(retrieval_q, k=1)
                # a banking question that passed the guard only needs a relevant guide; anything else needs a clear match
                bar = ANSWERABLE if BANKING_HINT.search(clean) else ANSWERABLE + 0.15
                if hits and hits[0]["score"] >= bar:
                    state.flags.append(f"planner_{plan.intent}_overridden")
                    plan.intent = "answer"
                    plan.steps = [s for s in plan.steps if s.tool != "connect_to_agent"]
            if plan.intent == "answer" and not plan.steps:
                plan.steps = [Step(tool="search_guides", args={"query": retrieval_q})]
            if (plan.intent in ("answer", "escalate") and state.role == "customer" and not state.account
                    and not any(s.tool.endswith("calculator") for s in plan.steps)
                    and not any(s.tool == "search_guides" and s.args.get("query") == retrieval_q for s in plan.steps)):
                # always search the customer's own words too: the planner's rewritten queries missed guides that the
                # plain question finds (in the real run, 11 of 16 "retrieval misses" had every gold guide in the top 3 for the plain question).
                # This also holds when the planner planned no search at all (only a status check): the answer must still come from a guide.
                plan.steps.insert(0, Step(tool="search_guides", args={"query": retrieval_q}, purpose="the customer's own words"))
            if plan.intent in ("answer", "escalate") and state.role == "customer" and not state.account:
                # a multi-part question ("close my card and remove the autopay") needs a guide for every part
                parts = split_question(clean) if not follow_up else []
                queried = {str(s.args.get("query", "")).lower() for s in plan.steps if s.tool == "search_guides"}
                at = 1 if plan.steps and plan.steps[0].purpose == "the customer's own words" else 0
                for i, part in enumerate(parts if len(parts) > 1 else []):
                    if i and DEPENDENT.search(part):
                        # "...and how long will the hold last?" / "...remove the autopay linked to it": the later part leans on
                        # the first one, so search it with the first part's banking terms ("cheque", "deposit", "card")
                        context = [w for w in dict.fromkeys(m.group(0).lower() for m in BANKING_HINT.finditer(parts[0])) if w not in part.lower()]
                        part = f"{part} {' '.join(context[:3])}".strip()
                    if part.lower() not in queried:   # parts go first so a tight step budget still covers every part
                        plan.steps.insert(at, Step(tool="search_guides", args={"query": part}, purpose="one part of the question"))
                        at += 1
            if plan.intent == "escalate" and not any(s.tool == "connect_to_agent" for s in plan.steps):
                plan.steps.append(Step(tool="connect_to_agent", args={"reason": "customer asked for an action", "summary": clean[:300]}))
            if state.role == "customer" and not state.account and FAILURE.search(clean) and service_and_time(clean)["service"] != "all" and not any(
                    s.tool in STATUS_TOOLS for s in plan.steps):
                # a customer reporting a failure: check the live incident analysis first, so a known issue is announced
                plan.steps.insert(0, Step(tool="check_service_status", args=service_and_time(clean), purpose="known issue?"))
            if plan.intent == "escalate" and not any(s.tool == "search_guides" for s in plan.steps):
                plan.steps.insert(0, Step(tool="search_guides", args={"query": retrieval_q}))
            if state.role == "customer":
                # live status first: a known issue decides what the rest of the reply should say
                plan.steps.sort(key=lambda st: st.tool not in ("check_service_status", "check_transaction"))
            if follow_up:
                for s in plan.steps:
                    if s.tool == "search_guides" and prior.lower() not in str(s.args.get("query", "")).lower():
                        s.args["query"] = f"{s.args.get('query', clean)} {prior}"
            span.set_attribute("plan.intent", plan.intent)
            span.set_attribute("plan.steps", json.dumps([s.model_dump() for s in plan.steps])[:1500])
        send("plan", intent=plan.intent, reason=plan.reason, sub_questions=plan.sub_questions,
             steps=[s.model_dump() for s in plan.steps], retries=state.usage.json_retries)

        if plan.intent == "refuse":
            return self._final(state, "refuse", REFUSALS["refuse_oos"]) | {"refusal": "planner"}
        if plan.intent == "clarify":
            return self._final(state, "clarify", self._clarifying_question(retrieval_q))

        # 4. Execute -----------------------------------------------------------------------------
        sub_questions = plan.sub_questions or [retrieval_q]
        with tracer.start_as_current_span("executor"):
            for step in plan.steps:
                if state.known_issue and step.purpose in ("the customer's own words", "one part of the question"):
                    # the customer's problem is a known incident and its article is already read: general guides would only
                    # crowd the reply and use up the step budget the writer needs
                    continue
                self._execute(state, step, send)
                if state.over_budget(reserve=2):
                    break

        if state.no_agent and plan.intent == "escalate":
            # the request needs a person and nobody is on duty: say so plainly instead of promising a reply
            return self._final(state, "escalate", NO_AGENT, status="no_agent", sub_questions=sub_questions) | {"handoff_reason": "no_agent"}
        if not state.evidence and state.role == "customer" and not state.account and retrieval_q not in state.searched:
            # the planned searches failed (e.g. bad arguments): look up the customer's own words once before giving up
            self._execute(state, Step(tool="search_guides", args={"query": retrieval_q}, purpose="the customer's own words"), send)
        if not state.evidence and not any(r["tool"].endswith("calculator") or r["tool"] in STATUS_TOOLS for r in state.tool_results):
            if plan.intent == "escalate" and state.handoff:
                return self._final(state, "escalate", HANDOFF_ACTION, sub_questions=sub_questions)
            if state.role == "customer":
                # banking question the guides can't answer: hand over to a person instead of a dead end
                self._execute(state, Step(tool="connect_to_agent", args={"reason": "no guide found", "summary": clean[:300]}), send)
                if state.handoff:
                    return self._final(state, "escalate", HANDOFF_NO_GUIDE, status="handed_over", sub_questions=sub_questions) | {"handoff_reason": "no_guide"}
                if state.no_agent:
                    return self._final(state, "escalate", NO_AGENT, status="no_agent", sub_questions=sub_questions) | {"handoff_reason": "no_agent"}
            return self._final(state, "answer", REFUSALS["no_guide"], status="no_evidence", sub_questions=sub_questions) | {"refusal": "no_guide"}

        # 5. Write + critique loop ---------------------------------------------------------------
        feedback, critique, answer = None, None, None
        for revision in range(3):
            limit = state.over_budget(reserve=1)   # a draft is only worth writing if the critic can still check it
            if limit:
                if answer is None:   # no draft at all: the request really was cut short
                    state.flags.append(f"stopped: {limit}")
                    send("warning", message=f"Stopped early: {limit} reached.")
                else:                # a checked draft exists; only further revisions are skipped
                    state.flags.append("revisions_capped")
                break
            state.steps += 1
            with tracer.start_as_current_span("writer"):
                ctx = {"question": clean, "evidence": state.evidence, "tool_results": state.tool_results, "role": state.role,
                       "intent": plan.intent, "sub_questions": sub_questions, "feedback": feedback, "revision": revision}
                draft, raw = call_json(self.llm, answer_messages(clean, state.evidence, state.tool_results, plan.intent, feedback, state.role),
                                       "answer", role="writer", usage=state.usage, context=ctx, retries=self.settings.json_retries)
            if draft is None:
                state.flags.append("writer_fallback")
                answer = self._extractive(state, plan.intent)
                send("draft", answer=answer, fallback=True)
                break
            answer = draft.answer
            send("draft", answer=answer, revision=revision)

            state.steps += 1
            with tracer.start_as_current_span("critic") as span:
                issues = self._programmatic_checks(state, answer, sub_questions, plan.intent)
                ctx = {"question": clean, "draft": answer, "evidence": state.evidence, "sub_questions": sub_questions, "intent": plan.intent,
                       "searched": state.searched, "issues": issues, "tool_results": state.tool_results}
                verdict, _ = call_json(self.llm, critic_messages(clean, answer, state.evidence, sub_questions), "critique",
                                       role="critic", usage=state.usage, context=ctx, retries=1)
                missing = []
                if verdict and verdict.verdict == "revise":
                    issues += [i for i in verdict.issues if i not in issues]
                    missing = [m for m in verdict.missing if m not in state.searched][:2]
                critique = {"verdict": "pass" if not issues else "revise", "issues": issues, "missing": missing}
                span.set_attribute("critic.verdict", critique["verdict"])
                span.set_attribute("critic.issues", "; ".join(issues)[:500])
            send("critique", **critique, revision=revision)
            if not issues:
                break
            if revision == 2:
                state.flags.append("critic_unresolved")
                if any(i.startswith(("asks the customer", "claims an account", "contains a link", "echoes")) for i in issues):
                    answer = self._extractive(state, plan.intent)  # never ship an unsafe draft
                elif state.evidence and any(i.startswith(GROUNDING_ISSUES) or "not supported" in i for i in issues):
                    # the writer kept adding things the guides don't say: send the guide's own steps instead of a guess
                    state.flags.append("ungrounded_draft_replaced")
                    answer = self._extractive(state, plan.intent)
                break
            for query in missing:
                self._execute(state, Step(tool="search_guides", args={"query": query}, purpose="critic: missing part"), send)
            feedback = issues

        if answer is None:
            answer = self._extractive(state, plan.intent)
        status = "completed" if not any(f.startswith("stopped") for f in state.flags) else "budget_stopped"
        result = self._final(state, plan.intent, answer, status=status, sub_questions=sub_questions, critique=critique)
        if state.role == "customer" and result["intent"] == "answer" and not state.handoff:
            # close like a person would: a lost or stolen card gets the offer to report it through an agent,
            # every other answer asks whether there is anything else
            product = next((name for key, name in RATE_PRODUCTS if re.search(rf"\b{key}\b", clean, re.I)), "")
            top = state.evidence[0] if state.evidence else None
            top_text = (top["title"] + " " + " ".join(top["sections"])).lower() if top else ""
            rates_guide = bool(top) and "rate" in top["title"].lower() and \
                all(w in top_text for w in RATE_PRODUCT_WORDS.get(product, (product,) if product else ()))
            if RATE_Q.search(clean) and "%" not in clean and not rates_guide:
                # no guide gives the rate for this product: say so, never quote a number or answer a nearby guide
                result["answer"] = (f"I can't tell you today's {product + ' ' if product else ''}interest rate: the bank's current rates "
                                    "aren't in our help guides, and I won't guess a number.")
                result["sources"], result["evidence"] = [], []
                if self.memory.agent_available():
                    result["answer"] += "\n\n" + RATE_OFFER
                    result["offer_agent"] = True
                else:
                    result["answer"] += " Please check the rate shown in the app or Netbanking before you confirm.\n\n" + ANYTHING_ELSE
            elif (LOST_CARD.search(clean) or BLOCK_CARD.search(clean)) and self.memory.agent_available():   # offer a person only while one is on duty
                result["answer"] += "\n\n" + AGENT_OFFER
                result["offer_agent"] = True
            elif ANYTHING_ELSE not in result["answer"]:
                result["answer"] += "\n\n" + ANYTHING_ELSE
        return result

    # ------------------------------------------------------------------------------------------
    def _execute(self, state, step, send):
        if step.tool == "search_guides":
            # a small model adds arguments the tool doesn't take ("top_k", "filters"); keep the ones it does
            args = {k: v for k, v in step.args.items() if k in ("query", "topic", "k")}
            if not str(args.get("query") or "").strip():
                args["query"] = state.question
            step = Step(tool=step.tool, args=args, purpose=step.purpose)
        if step.tool == "check_service_status" and state.role == "customer":
            # the day and time come from the customer's own words, not from the model's guess
            asked = service_and_time(state.question, self.settings.now().isoformat())
            args = {k: v for k, v in step.args.items() if k in ("service", "time", "date")}
            if asked.get("date"):
                args["date"] = asked["date"]
            args["time"] = asked["time"]
            step = Step(tool=step.tool, args=args, purpose=step.purpose)
        if step.tool == "connect_to_agent":
            # attach the known incident this chat matched, so the support agent sees the error and its cause
            linked = next((i for r in state.tool_results for i in ([r["result"].get("incident")] if r["tool"] == "check_transaction" else
                           [x.get("reference") for x in r["result"].get("incidents", [])] if r["tool"] == "check_service_status" else [])
                           if i), None)
            step.args = {**step.args, "incident": linked if isinstance(linked, str) else (linked or {}).get("id")}
        key = (step.tool, json.dumps(step.args, sort_keys=True))
        if key in state.seen_calls:
            state.flags.append("loop_prevented")
            send("warning", message=f"Skipped repeated call {step.tool}{step.args} (loop guard).")
            return
        limit = state.over_budget(reserve=2)
        if limit and step.tool != "connect_to_agent":   # handing over to a person is never cut off by the budget
            state.flags.append(f"stopped: {limit}")
            send("warning", message=f"Stopped early: {limit} reached.")
            return
        state.seen_calls.add(key)
        state.steps += 1
        state.tool_calls += 1
        send("tool_call", tool=step.tool, args=step.args, purpose=step.purpose)
        t = time.perf_counter()
        try:
            result = self.tools.run(step.tool, step.args, session_id=state.session_id, role=state.role, user=state.user)
        except ToolError as error:
            state.tool_errors += 1
            send("tool_error", tool=step.tool, error=str(error))
            log_error("tool_error", f"{step.tool}: {error}", source="agent", session=state.session_id)
            if step.tool == "check_transaction" and state.role == "customer":
                state.notices.append(f"I couldn't check that transaction: {error}.")
            if step.tool == "search_guides" and step.args.get("topic"):   # recover: retry without the topic filter
                retry = Step(tool="search_guides", args={k: v for k, v in step.args.items() if k != "topic"}, purpose="retry")
                return self._execute(state, retry, send)
            return
        ms = round((time.perf_counter() - t) * 1000, 1)
        if step.tool == "search_guides":
            hits = [h for h in result["hits"] if h["guide_id"] not in state.exclude] or result["hits"]
            query = step.args.get("query", "")
            state.searched[query] = hits
            send("tool_result", tool=step.tool, ms=ms, summary=[f"{h['guide_id']} {h['title']} ({h['score']})" for h in hits])
            # executor selection: read the top guide, and the runner-up when it is nearly as relevant
            chosen = [h for i, h in enumerate(hits[:2]) if h["score"] >= ANSWERABLE and (i == 0 or h["score"] >= 0.9 * hits[0]["score"])]
            if step.purpose.startswith("critic"):
                chosen = [h for h in chosen[:1] if self.tools.retriever.relevance(state.question, h["guide_id"]) >= ANSWERABLE]
            if step.purpose.startswith("known-issue article") and chosen:
                state.known_issue = True
                state.known_issue_ids.update(h["guide_id"] for h in chosen[:1])
            if step.purpose == "one part of the question" and chosen:
                state.part_guides.setdefault(query, chosen[0]["guide_id"])
            for h in chosen:
                if h["guide_id"] not in state.evidence_ids:
                    self._execute(state, Step(tool="read_guide", args={"guide_id": h["guide_id"]}, purpose=f"evidence for '{query[:40]}'"), send)
        elif step.tool == "read_guide":
            if result["id"] not in state.evidence_ids:
                state.evidence_ids.append(result["id"])
                state.evidence.append(result)
            if result.get("sanitized"):
                state.flags.append("document_injection_removed")
                send("warning", message="Removed instruction-like text from a retrieved document.")
            send("tool_result", tool=step.tool, ms=ms, summary=[f"[{len(state.evidence)}] {result['title']}"])
        else:
            if step.tool == "connect_to_agent":
                state.handoff = result["handoff"]
                state.no_agent = bool(result.get("unavailable"))
            reported_failure = state.role != "customer" or step.tool == "check_transaction" or bool(FAILURE.search(state.question))
            state.tool_results.append({"tool": step.tool, "args": step.args, "result": result})
            send("tool_result", tool=step.tool, ms=ms, summary=[json.dumps(result)[:200]], result=result)
            linked = result.get("incident") or (result.get("incidents") or [None])[0] if step.tool in ("check_transaction", "check_service_status") else None
            if linked and linked.get("customer_message") and reported_failure:
                # the customer's problem is explained by a known incident: fetch the matching known-issue article
                self._execute(state, Step(tool="search_guides", args={"query": linked["customer_message"], "k": 2},
                                          purpose="known-issue article for the linked incident"), send)
            if step.tool == "analyze_incident" and result.get("root_cause"):
                # chain the obvious next step in code: fetch the runbook / postmortem for the diagnosed failure mode
                label = result["root_cause"]["label"]
                self._execute(state, Step(tool="search_guides", args={"query": f"runbook postmortem {label}", "k": 3},
                                          purpose="runbook for the diagnosed root cause"), send)

    def _clarifying_question(self, question):
        """One clarifying question for a vague request, naming the closest topics the help guides actually cover."""
        titles = []
        for hit in self.tools.retriever.search(question[:300], k=6, audience="customer"):   # customer guides only, never runbooks
            if hit["score"] < ANSWERABLE:
                continue
            t = self.tools.corpus.guides[hit["guide_id"]].title
            if t and t not in titles:
                titles.append(t)
        if len(titles) >= 2:
            options = "; ".join(t[0].lower() + t[1:] for t in titles[:3])
            return (f"Could you tell me a bit more about what you need? For example, is it one of these: {options}? "
                    "Or tell me which card, account or payment it is about and what happened.")
        return ("Could you tell me a bit more? Which card, account or payment is this about, and what happened? "
                "The help guides cover accounts, cards, UPI, transfers, loans, deposits, statements, fraud and account access.")

    def _programmatic_checks(self, state, answer, sub_questions, intent):
        issues = check_output(answer)
        if ANSWER_EXAMPLE["answer"][:30] in answer:
            issues.append("echoes the example answer from the instructions")
        cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
        if any(n < 1 or n > len(state.evidence) for n in cited):
            issues.append("cites a guide number that was not provided")
        if state.evidence and not cited:
            issues.append("no citations")
        support = set()
        for g in state.evidence:
            support |= set(words(g["title"] + " " + " ".join(g["sections"])))
        for r in state.tool_results:
            support |= set(re.findall(r"[a-z0-9]+", json.dumps(r["result"]).lower()))
        tokens = [t for t in words(answer) if not t.isdigit()]
        content = [t for t in tokens if t not in ALLOWED_WORDS]
        if len(content) >= 4:
            grounded = sum(t in support or t in words(state.question) for t in content) / len(content)
            if grounded < GROUNDED:
                issues.append(f"only {grounded:.0%} of the answer is grounded in the guides")
        for r in state.tool_results:
            res = r["result"]
            for key in ("emi", "maturity_value"):
                if key in res:
                    shown = {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", answer) if x.replace(",", "").replace(".", "").isdigit()}
                    if not any(abs(v - res[key]) <= max(1, 0.005 * res[key]) for v in shown):
                        issues.append(f"does not state the calculated {key}")
        if intent == "escalate" and state.handoff and "agent" not in answer.lower():
            issues.append("does not say the chat is being handed to a support agent")
        return issues

    def _extractive(self, state, intent):
        """Deterministic answer built straight from evidence: the last-resort fallback."""
        lines = []
        if intent == "escalate":
            lines.append(HANDOFF_ACTION)
        for r in state.tool_results:
            res = r["result"]
            if "emi" in res:
                lines.append(f"Estimated EMI: ₹{res['emi']:,.2f} per month for {res['months']} months at {res['annual_rate']}% "
                             f"(total interest ₹{res['total_interest']:,.2f}, total payable ₹{res['total_payable']:,.2f}).")
            if "maturity_value" in res:
                lines.append(f"Estimated maturity value: ₹{res['maturity_value']:,.2f} (interest ₹{res['interest']:,.2f}).")
            if r["tool"] in STATUS_TOOLS:
                lines.append(describe_tool_result(r["tool"], res))
        for n, g in enumerate(state.evidence, 1):
            s = g["sections"]
            block = f"{g['title']}\n1. {s[0]} [{n}]"
            if len(s) > 1:
                block += f"\n2. {s[1]} [{n}]"
            if len(s) > 2:
                block += f"\nWhat to check next: {s[2]} [{n}]"
            lines.append(block)
        return "\n\n".join(lines) or REFUSALS["no_guide"]
