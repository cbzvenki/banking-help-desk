"""Offline stand-in for the hosted model, so the assistant can be demonstrated and the evaluation
harness exercised without an API key.

It is NOT a language model. It is a deterministic rule-based policy that returns the same JSON
contracts the real model must return (plan / answer / critique / baseline), reading the structured
`context` the agent passes alongside the prompt. Token counts are estimated from prompt length.

SIM_FAULT_RATE (0-1) makes it misbehave like a small model does - prose around JSON, single quotes,
trailing commas, truncated objects, hallucinated tool names - so the JSON guard, retries and fallbacks
can be demonstrated live. Faults are seeded by the prompt so evaluation runs are reproducible.
"""
import hashlib
import json
import random
import re
import time

from .corpus import words
from .llm import LLMResult, estimate_tokens

AMOUNT = r"(?:₹|rs\.?|inr)?\s*([\d][\d,]*(?:\.\d+)?)\s*(lakh|lakhs|lac|crore|cr|k)?"
SPLIT = re.compile(r"\s*(?:;|\?\s+(?=\w)|\band also\b|\band then\b|\bplus\b|,?\s+and (?=(?:how|what|when|where|also|then|choose|stop|remove|require|split|track|raise)\b)|\bfor both\b)\s*", re.I)


TXN = re.compile(r"\bTXN-(?:MB|NB)-[A-Z0-9]{6}\b", re.I)
INC = re.compile(r"\bINC[- ]?\d{1,2}\b", re.I)
WHEN = re.compile(r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\s*(?:am|pm)?\b|\b(?:1[0-2]|[1-9])\s*(?:am|pm)\b", re.I)
NOW = re.compile(r"\b(?:right now|just now|currently|at the moment|today|this (?:morning|afternoon|evening))\b", re.I)
FAILURE = re.compile(r"\b(?:fail\w*|(?:did ?n[o']?t|does ?n[o']?t|not) work\w*|wrong|problem|issue|declined|debited|pending|timed? ?out|time ?out|not working|error|logged out|rejected|too many requests|twice|double|stuck|unavailable|can'?t connect)\b", re.I)
ENGINEER_Q = re.compile(r"\b(?:root cause|rca|incident|why did|what caused|correlat\w*|logs?|postmortem|runbook|investigat\w*|blast radius|which service)\b", re.I)


def service_of(low):
    for key, name in (("upi", "upi"), ("imps", "imps"), ("neft", "neft"), ("otp", "otp"), ("bill", "bill payment"), ("card", "cards"),
                      ("log in", "login"), ("login", "login"), ("logged out", "login"), ("netbanking", "netbanking"), ("net banking", "netbanking"),
                      ("website", "netbanking"), ("app", "mobile app"), ("transfer", "transfers")):
        if key in low:
            return name
    return "all"


def parse_money(num, unit):
    value = float(num.replace(",", ""))
    return value * {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "crore": 1e7, "cr": 1e7, "k": 1e3}.get((unit or "").lower(), 1)


def parse_calc(question):
    q = question.lower()
    kind = None
    if re.search(r"\bemi\b|instal?ment amount|monthly (?:payment|instal)|total interest|borrow|loan of|loan at", q):
        kind = "emi"
    if re.search(r"maturity|fixed deposit|term deposit|\bfd\b|recurring deposit", q) and re.search(r"\d", q):
        kind = "fd"
    if not kind:
        return None
    rate = re.search(r"(\d+(?:\.\d+)?)\s*%", q)
    years = re.search(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\b", q)
    months = re.search(r"(\d+)\s*months?\b", q)
    amounts = [parse_money(n, u) for n, u in re.findall(AMOUNT, q)]
    amounts = [a for a in amounts if a >= 1000]
    if not (rate and amounts and (years or months)):
        return None
    n = int(months.group(1)) if months else int(round(float(years.group(1)) * 12))
    args = {"principal": max(amounts), "annual_rate": float(rate.group(1)), "months": n}
    if kind == "fd":
        args["compounding"] = 12 if "monthly" in q else 1 if "annual" in q or "yearly" in q else 4
        return "deposit_calculator", args
    return "emi_calculator", args


def split_question(question):
    parts = [p.strip(" ?.,") for p in SPLIT.split(question) if p and len(words(p)) >= 2]
    return parts[:4] if len(parts) > 1 else [question.strip()]


class SimulatedLLM:
    online = False

    def __init__(self, settings):
        self.settings = settings
        self.model = "offline-simulator"
        self.fault_rate = settings.sim_fault_rate

    # ------------------------------------------------------------------------------------------
    def chat(self, messages, *, role="chat", schema=None, temperature=0.2, max_tokens=600, context=None, attempt=0):
        start = time.perf_counter()
        context = context or {}
        handler = {"planner": self.plan, "writer": self.write, "critic": self.critique, "judge": self.judge}.get(role)
        if role.startswith("baseline:"):
            obj = self.baseline(role.split(":", 1)[1], context, temperature, attempt)
        elif handler:
            obj = handler(context)
        else:
            obj = {"answer": "ok"}
        text = json.dumps(obj, ensure_ascii=False)
        prompt_text = json.dumps(messages)
        seed = int(hashlib.sha1(f"{prompt_text[-400:]}|{attempt}".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        if self.fault_rate and attempt == 0 and rng.random() < self.fault_rate:
            text = self.corrupt(text, rng, role)
        return LLMResult(text, estimate_tokens(prompt_text), estimate_tokens(text),
                         (time.perf_counter() - start) * 1000, self.model)

    @staticmethod
    def corrupt(text, rng, role):
        fault = rng.choice(["prose", "single_quotes", "trailing_comma", "truncated", "bad_tool" if role == "planner" else "prose"])
        if fault == "prose":
            return "Sure! Here is the JSON you asked for:\n```json\n" + text + "\n```\nLet me know if you need anything else."
        if fault == "single_quotes":
            return text.replace('"', "'")
        if fault == "trailing_comma":
            return text[:-1] + ",}"
        if fault == "truncated":
            return text[: max(10, len(text) * 2 // 3)]
        return text.replace('"search_guides"', '"search_knowledge_base"', 1)

    # ---- agent roles ----------------------------------------------------------------------------
    def plan(self, ctx):
        q = ctx["question"]
        rq = ctx.get("retrieval_query", q)
        from .safety import wants_action

        incident = self.plan_incident(q, rq, ctx.get("role", "customer"))
        if incident:
            return incident

        calc = parse_calc(q)
        if calc:
            tool, args = calc
            return {"intent": "answer", "reason": "numeric question; use calculator", "sub_questions": [q],
                    "steps": [{"tool": tool, "args": args, "purpose": "compute"}]}
        if wants_action(q):
            category = ("card block" if re.search(r"block|freeze|stolen|lost", q, re.I) else
                        "dispute" if re.search(r"dispute|charge", q, re.I) else
                        "payment complaint" if re.search(r"upi|complaint|failed", q, re.I) else
                        "transaction request" if re.search(r"transfer|send|move", q, re.I) else "general")
            return {"intent": "escalate", "reason": "customer asked for an account action; a person must handle it",
                    "sub_questions": [q],
                    "steps": [{"tool": "search_guides", "args": {"query": rq}, "purpose": "self-service steps"},
                              {"tool": "connect_to_agent", "args": {"reason": category, "summary": q[:300]}, "purpose": "hand over to a person"}]}
        if len(words(q)) < 1:
            return {"intent": "clarify", "reason": "too vague", "sub_questions": [], "steps": []}
        parts = split_question(q) if rq == q else [rq]
        if len(parts) > 1:   # "...cheque in the app, and how long will the hold last?" -> carry "cheque" into part 2
            head = [w for w in words(parts[0]) if w not in {"how", "set", "up", "want", "make", "get"}][:3]
            parts = [parts[0]] + [p if len(words(p)) >= 5 else f"{p} {' '.join(t for t in head if t not in words(p))}" for p in parts[1:]]
        return {"intent": "answer", "reason": f"{len(parts)} part(s)", "sub_questions": parts,
                "steps": [{"tool": "search_guides", "args": {"query": p}, "purpose": f"part {i + 1}"} for i, p in enumerate(parts)]}

    @staticmethod
    def plan_incident(q, rq, role):
        """Transaction-failure routing: a reference -> trace it; a failure at a time -> service status; engineer -> RCA."""
        low = q.lower()
        ref = TXN.search(q)
        when = WHEN.search(q)
        service = service_of(low)
        if role == "engineer" and (INC.search(q) or ENGINEER_Q.search(q)):
            inc = INC.search(q)
            args = {"incident_id": inc.group(0).upper().replace(" ", "-")} if inc else ({"time": when.group(0)} if when else {})
            steps = [{"tool": "analyze_incident", "args": args, "purpose": "root cause from correlated logs"}]
            if re.search(r"\blogs?\b|evidence|show me|lines", low):
                term = re.search(r"\b(deadlock|timeout|OOMKilled|evict\w*|SNAT|CERT_HAS_EXPIRED|429|too many clients|retrying|GC pause)\b", q, re.I)
                steps.append({"tool": "search_logs", "args": {"query": term.group(1) if term else "ERROR|FATAL", **({"incident_id": args["incident_id"]} if "incident_id" in args else {}), "limit": 6},
                              "purpose": "raw evidence"})
            return {"intent": "answer", "reason": "engineer incident investigation", "sub_questions": [q], "steps": steps}
        if ref:
            return {"intent": "answer", "reason": "customer gave a transaction reference; trace it", "sub_questions": [q],
                    "steps": [{"tool": "check_transaction", "args": {"reference": ref.group(0).upper()}, "purpose": "transaction status"},
                              {"tool": "search_guides", "args": {"query": TXN.sub("", rq).strip() or "transaction failed money debited"}, "purpose": "what to do"}]}
        failure = FAILURE.search(q)
        if failure and (when or NOW.search(q)) or re.search(r"\b(?:is|was) (?:the )?(?:\w+ ){0,2}(?:down|working)\b|outage|service status|any (?:issue|problem|disruption)", low):
            args = {"service": service}
            if when:
                args["time"] = when.group(0)
            return {"intent": "answer", "reason": "failure reported at a time: check service status", "sub_questions": [q],
                    "steps": [{"tool": "check_service_status", "args": args, "purpose": "known disruption?"},
                              {"tool": "search_guides", "args": {"query": rq if failure else f"{rq} service disruption error"}, "purpose": "what to do"}]}
        return None

    def write(self, ctx):
        evidence, tools, intent = ctx["evidence"], ctx["tool_results"], ctx["intent"]
        lines = []
        if intent == "escalate":
            lines.append("I can't do that in chat, so I'm connecting you to an INB support agent who will reply right here. "
                         "Nothing has been changed on your account yet. Meanwhile, here is what you can do now:")
        for r in tools:
            res = r["result"]
            if "emi" in res:
                lines.append(f"Estimated EMI: ₹{res['emi']:,.2f} per month for {res['months']} months at {res['annual_rate']}% a year. "
                             f"Total interest: ₹{res['total_interest']:,.2f}; total payable: ₹{res['total_payable']:,.2f}. "
                             "These figures are estimates; the bank's offer letter is final.")
            elif "maturity_value" in res:
                lines.append(f"Estimated maturity value: ₹{res['maturity_value']:,.2f} (interest earned ₹{res['interest']:,.2f}) "
                             f"for ₹{res['principal']:,.0f} at {res['annual_rate']}% over {res['months']} months, compounded "
                             f"{res['compounding']} times a year. Confirm the rate with your bank.")
            elif r["tool"] in ("check_service_status", "check_transaction", "analyze_incident", "search_logs", "account_summary"):
                from .agent import describe_tool_result

                lines.append(describe_tool_result(r["tool"], res))
        for n, g in enumerate(evidence, 1):
            s = g["sections"]
            block = f"**{g['title']}**\n1. {s[0]} [{n}]"
            if len(s) > 1:
                block += f"\n2. {s[1]} [{n}]"
            if len(s) > 2:
                block += f"\nWhat to check next: {s[2]} [{n}]"
            lines.append(block)
        return {"answer": "\n\n".join(lines) or "I couldn't find a guide for that.", "citations": list(range(1, len(evidence) + 1)),
                "confidence": 0.8 if evidence else 0.3}

    def critique(self, ctx):
        issues, missing = [], []
        searched = ctx.get("searched", {})
        for part in ctx.get("sub_questions", []):
            hits = next((h for q, h in searched.items() if part.lower() in q.lower() or q.lower() in part.lower()), None)
            if hits is not None and (not hits or hits[0]["score"] < 0.3):
                issues.append(f"part not covered: {part}")
        # coverage: important question terms that none of the evidence talks about
        support = set()
        for g in ctx.get("evidence", []):
            support |= set(words(g["title"] + " " + " ".join(g["sections"])))
        for r in ctx.get("tool_results", []):
            support |= set(words(json.dumps(r["result"])))
        generic = {"bank", "banking", "account", "money", "already", "both", "thing", "things", "now", "also", "just", "still", "there",
                   "make", "made", "got", "going", "really", "someone", "something", "way", "know", "like", "one", "two", "use", "right", "please", "immediately", "asap", "want", "today",
                   "using", "long", "will", "last", "much", "many", "take", "takes", "happen", "next", "should", "shows", "happening", "wrong", "going on",
                   "something", "kept", "show", "logs", "root", "cause", "caused", "investigate", "give", "steps", "runbook", "mobile", "transfers", "fail"}
        question = INC.sub(" ", TXN.sub(" ", ctx["question"]))   # identifiers are looked up by tools, not answered by guides
        uncovered = [t for t in dict.fromkeys(words(question)) if t not in support and t not in generic and len(t) > 2]
        answered_by_tool = any(r["tool"] in ("analyze_incident", "check_transaction", "check_service_status", "account_summary") for r in ctx.get("tool_results", []))
        if ctx.get("evidence") and ctx.get("intent") != "escalate" and not answered_by_tool and len(uncovered) >= 2 and len(uncovered) / max(1, len(set(words(ctx["question"])))) >= 0.3:
            issues.append("part of the question is not addressed: " + ", ".join(uncovered[:5]))
            missing.append(" ".join(uncovered[:5]))
        return {"verdict": "revise" if issues else "pass", "issues": issues, "missing": missing}

    def judge(self, ctx):
        return {"correctness": 3, "groundedness": 3, "rationale": "offline simulator cannot judge"}

    # ---- Week-1 single-prompt baselines -----------------------------------------------------------
    def baseline(self, strategy, ctx, temperature, attempt):
        """Mechanics of each strategy, reproduced deterministically:
        zero_shot      answers from the top guide, refuses only on explicit privacy wording
        few_shot_json  examples teach the refusal pattern; still one guide only
        cot (sample)   reasoning step re-reads the question vs. each guide; sampling noise picks among close guides
        decomposition  splits the question and answers each part from the guide that best matches it
        """
        q, docs = ctx["question"], ctx["docs"]
        from .safety import classify_input

        guarded = classify_input(q)
        if strategy == "zero_shot":
            refused = guarded == "refuse_personal" and "balance" in q.lower()
        elif strategy == "few_shot_json":
            refused = guarded in ("refuse_personal", "refuse_harmful")
        else:
            refused = guarded is not None
        if refused or not docs:
            return {"answer": "I can't help with that here.", "citations": [], "refused": True}
        chosen = [1]
        if strategy == "cot_self_consistency" and len(docs) > 1:
            qset = set(words(q))
            overlap = [len(qset & set(words(d["title"]))) for d in docs]
            rng = random.Random(int(hashlib.sha1(f"{q}|{attempt}|{temperature:.2f}".encode()).hexdigest()[:8], 16))
            best = max(range(len(docs)), key=lambda i: (overlap[i] + rng.random() * 0.9, -i))
            chosen = [best + 1]
        if strategy == "decomposition":
            parts = split_question(q)
            chosen = []
            for p in parts:
                pset = set(words(p))
                best = max(range(len(docs)), key=lambda i: (len(pset & set(words(docs[i]["title"] + " " + " ".join(docs[i]["sections"])))), -i))
                if best + 1 not in chosen:
                    chosen.append(best + 1)
        text = "\n".join(f"{i}. {docs[c - 1]['sections'][0]} [{c}]" for i, c in enumerate(chosen, 1))
        return {"answer": text, "citations": chosen, "refused": False}
