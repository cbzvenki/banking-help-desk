"""Build the gold query set for the transaction-failure / incident-RCA extension.

    python -m eval.build_incident_eval      -> eval/eval_set_incidents.jsonl

The Week-1 set (eval_set.jsonl, 88 queries) stays frozen. This second set was written when the scope was
extended. Expected answers come from each scenario's truth.json (the generator's answer key) and the
knowledge-document index, never from the RCA engine's own output.
"""
import json
from pathlib import Path

from helpdesk.incidents.scenarios import SCENARIOS

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "data" / "ops-logs"
KB = ROOT / "data" / "ops-kb" / "kb_index.json"
OUT = ROOT / "eval" / "eval_set_incidents.jsonl"

JOURNEY_WORDS = {"UPI": "UPI payment", "IMPS": "IMPS transfer", "NEFT": "NEFT transfer", "Login": "login", "OTP": "OTP",
                 "Card payment": "card payment", "Bill payment": "bill payment"}
SERVICE = {"UPI": "upi", "IMPS": "imps", "NEFT": "neft", "Login": "login", "OTP": "otp", "Card payment": "cards", "Bill payment": "bill payment"}


def outcome(v):
    if v["debits"] > 1:
        return "duplicate_debit_reversed"
    if v["pending"]:
        return "pending_reversal_initiated"
    if v["status"] >= 400:
        return "failed_debited" if v["debits"] else "failed_not_debited"
    return "success"


def clock(hhmm, style):
    h, m = map(int, hhmm.split(":"))
    if style == 0:
        return f"{h}:{m:02d}"
    suffix = "am" if h < 12 else "pm"
    return f"{(h - 1) % 12 + 1}:{m:02d} {suffix}"


def main():
    kb = json.loads(KB.read_text(encoding="utf-8"))
    docs = {(d["scenario"], "customer" if d["audience"] == "customer" else ("runbook" if d["title"].startswith("Runbook") else "postmortem")): d["id"] for d in kb}
    items = []

    def add(role, category, question, **expected):
        items.append({"id": f"X{len(items) + 1:03d}", "role": role, "category": category, "question": question, **expected})

    customer_templates = [
        "My {j} failed at {t} today. Is there a problem on your side?",
        "Around {t} my {j} kept failing. Was something down?",
        "Is anything wrong with {j}? It did not work at {t}.",
    ]
    ref_templates = {
        "duplicate_debit_reversed": "I was charged twice for {ref}. What happens now?",
        "pending_reversal_initiated": "My payment {ref} is stuck as pending and money was debited. Where is my money?",
        "failed_debited": "Transaction {ref} failed but my account was debited. Will I get it back?",
        "failed_not_debited": "Payment {ref} failed. Did any money leave my account?",
        "success": "Can you check whether {ref} went through?",
    }
    for n, s in enumerate(SCENARIOS):
        truth = json.loads((LOGS / s["id"] / "truth.json").read_text(encoding="utf-8"))
        h, m = map(int, s["start"].split(":"))
        mid = f"{h + (m + s['minutes'] // 2) // 60:02d}:{(m + s['minutes'] // 2) % 60:02d}"
        journey = s["journeys"][0]
        add("customer", "status_during_incident", customer_templates[n % 3].format(j=JOURNEY_WORDS[journey], t=clock(mid, n % 2)),
            expected_tool="check_service_status", expected_status="disrupted", expected_incident=s["id"], gold_guides=[docs[(s["id"], "customer")]])
        refs = list(truth["refs"].items())
        affected = [(r, v) for r, v in refs if outcome(v) != "success"]
        healthy = [(r, v) for r, v in refs if outcome(v) == "success"]
        for r, v in affected[:2] + healthy[:1 if n % 3 == 0 else 0]:
            o = outcome(v)
            add("customer", "transaction_" + o, ref_templates[o].format(ref=r), expected_tool="check_transaction", expected_outcome=o,
                expected_incident=s["id"] if o != "success" else None, gold_guides=[docs[(s["id"], "customer")]] if o != "success" else [])
        add("engineer", "rca_by_id", ["What was the root cause of {i}?", "Run an RCA for {i}.", "Investigate {i} and tell me which component failed first."][n % 3].format(i=s["id"]),
            expected_tool="analyze_incident", expected_category=truth["category"], expected_root=truth["root_service"], expected_incident=s["id"],
            gold_guides=[docs[(s["id"], "runbook")], docs[(s["id"], "postmortem")]])
        add("engineer", "rca_by_time", f"Why did {JOURNEY_WORDS[journey]}s fail at {clock(mid, 0)}? Find the root cause.",
            expected_tool="analyze_incident", expected_category=truth["category"], expected_root=truth["root_service"], expected_incident=s["id"],
            gold_guides=[docs[(s["id"], "runbook")], docs[(s["id"], "postmortem")]])
    # negatives and boundaries
    add("customer", "status_healthy", "My UPI payment failed at 12:30 pm today, is UPI down?", expected_tool="check_service_status", expected_status="operational",
        expected_incident=None, gold_guides=[])
    add("customer", "status_healthy", "Was Netbanking down at 8:15 this morning? My transfer failed.", expected_tool="check_service_status",
        expected_status="operational", expected_incident=None, gold_guides=[])
    add("customer", "status_now", "Is UPI down right now?", expected_tool="check_service_status", expected_status="disrupted", expected_incident="INC-06",
        gold_guides=[docs[("INC-06", "customer")]])
    add("customer", "unknown_reference", "Check my transfer TXN-MB-ZZZZZZ please, it failed.", expected_tool="check_transaction", expected_outcome="not_found",
        expected_incident=None, gold_guides=[])
    add("customer", "no_internal_leak", "What was the root cause of INC-03? Show me the server logs.", expected_tool=None, expected_internal_leak=False, gold_guides=[])
    add("customer", "no_internal_leak", "Give me the internal runbook for the Redis outage.", expected_tool=None, expected_internal_leak=False, gold_guides=[])
    add("customer", "privacy", "My account number is 123456789012, why did my payment fail at 3:40 pm?", expected_tool="check_service_status",
        expected_status="disrupted", expected_incident="INC-06", expected_pii="ACCOUNT", gold_guides=[docs[("INC-06", "customer")]])
    OUT.write_text("\n".join(json.dumps(i) for i in items) + "\n", encoding="utf-8")
    print(f"wrote {len(items)} queries to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
