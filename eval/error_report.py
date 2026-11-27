"""Error report: the app's error log in depth, plus the evaluation's failure classification.

    python -m eval.error_report            # writes deliverables/final/error_report.md (+ .docx and .pdf)

Run it on the machine where the app ran (the Codespace), after the demo or a test session: the counts come from
that machine's .state/errors.db, the hand-over times from .state/memory.db and the trace links from the audit trail.
The evaluation part comes from eval/results/agent.json. With an empty log it still writes the report and says so.

Sections: how errors are logged; the classification with likely causes and fixes; overview; by category; by component;
trend over time; top recurring errors; model endpoint retry outcomes; hand-over response times; recent errors with
their traces; the evaluation failure classification; recommended actions.
"""
from collections import Counter, defaultdict
import datetime
import json
from pathlib import Path
import re
import statistics

from eval.export_docs import to_word_and_pdf
from helpdesk.errorlog import CATEGORIES, SEVERITIES, error_log

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deliverables" / "final"
FAILURES = {
    "tool_call_error": ("Tool-call error", "A tool failed, was not called when it had to be, or got wrong arguments."),
    "retrieval_miss": ("Retrieval miss", "A gold guide never appeared in any search result."),
    "hallucination": ("Hallucination", "An invalid citation, text not grounded in the guides, or numbers not from a tool."),
    "reasoning_error": ("Reasoning error", "Everything else: wrong intent (over- or under-refusal), or the right guide was retrieved but not used."),
}
# evaluation failure type: (likely root cause, fix)
FAILURE_FIXES = {
    "tool_call_error": ("The planner skipped a required tool or passed a malformed argument (account, reference or time).",
                        "Tighten the tool schema and planner examples; validate arguments before the call."),
    "retrieval_miss": ("The question's wording is far from the guide's text, or the guide is split across chunks.",
                       "Add synonyms to the guide titles, try section + window chunking, raise top-k before reranking."),
    "hallucination": ("The model wrote beyond the retrieved text or cited a guide it did not use.",
                      "The critic already replaces ungrounded drafts with guide text; add the case to the critic's tests."),
    "reasoning_error": ("Wrong intent: an in-scope question refused, or an out-of-scope one answered.",
                        "Add the query pattern to the planner's few-shot examples and to the scope rules."),
}
# app error category: (likely root cause, how to check, fix or prevention)
CAUSES = {
    "request_failed": ("A bug or an unhandled input in the chat pipeline.", "The trace of the request and the stack in .state/logs/errors.log.",
                       "Fix the code path; add a regression test with the redacted question."),
    "llm_http_error": ("The course model server is down, overloaded or unreachable (firewall, VPN, wrong LLM_BASE_URL or key).",
                       "`python check_endpoints.py`; the admin status shows online or offline.",
                       "Check .env and the Codespaces secrets; retry later; the 1-request-per-key limit means no parallel runs."),
    "llm_bad_json": ("The 8B model drifted from the JSON format on a long or unusual prompt.", "The raw output is kept in the error's detail.",
                     "Shorter prompts, more format examples; the repair step and safe default already contain the impact."),
    "embedding_fallback": ("The embedding server (vm02) was unreachable or rejected the key.", "`python check_endpoints.py` (embeddings line).",
                           "Fix EMBED_API_KEY or the network; restart the app to go back to remote embeddings."),
    "tool_error": ("A tool got an argument it cannot use (unknown reference, bad time) or its data was missing.",
                   "The tool name and the error are in the message; open the trace.", "Validate arguments in the planner; add the case to the tool's tests."),
    "budget_stop": ("A question needed more steps than the budget allows, often a planner loop.", "The trace shows the repeated steps.",
                    "Improve the plan for that question type; raise the budget only if answers stay grounded."),
    "handoff_cancelled": ("No engineer accepted within the time limit, or the last engineer signed out or went Away.",
                          "Section 9 below and the engineer console's presence.", "Keep at least one engineer Available during service hours; review HANDOFF_ACCEPT_SECONDS."),
    "llm_retry": ("Rate limit (60 requests a minute, one active request per key) or a brief server hiccup.", "Section 8 below: most retries recover.",
                  "No action while retries recover; avoid running the evaluation and the demo on the same key at once."),
    "no_agent": ("A customer asked for a person while nobody was on duty.", "The audit report lists who asked and when.",
                 "Staff the console; the customer already gets the helpline and complaint route."),
    "no_guide": ("The question is in scope but no guide covers it (a content gap).", "The redacted questions in section 7.",
                 "Write or extend a guide for the recurring questions, then re-index."),
    "guardrail_block": ("Prompt injection, a request for sensitive data, or an off-topic question.", "The redacted message.",
                        "Expected behaviour; review only if a genuine banking question is blocked (over-refusal)."),
}


def table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
                     + ["| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |" for r in rows])


def when(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%d %b %Y %H:%M") if ts else "–"


def minutes(seconds):
    return "–" if seconds is None else (f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.1f} min")


def pattern(message):
    """A message with its variable parts (ids, numbers, the customer's question) removed, so repeats group together."""
    m = re.sub(r"\bHO-[0-9A-F]{6}\b", "HO-…", message)
    m = re.sub(r"^((?:Declined|No answer in the guides|No engineer available|Answered[^:]*|Asked to clarify)): .*", r"\1: <question>", m)
    m = re.sub(r"\d+(\.\d+)?", "N", m)
    return m[:120]


def reason(message):
    m = re.search(r"HTTP \d+|\w+(?:Error|Exception|Timeout)", message)
    return m.group(0) if m else "other"


def load_errors(log):
    with log.lock:
        return [dict(r) for r in log.db.execute("SELECT * FROM errors ORDER BY ts").fetchall()]


def open_memory():
    from helpdesk.config import settings
    from helpdesk.memory import Memory

    return Memory(settings.state_dir / "memory.db")


def trace_for(err, audit_by_session):
    """The trace of the question that raised this error: the audit row of the same session closest in time (within 2 min)."""
    best = None
    for a in audit_by_session.get(err["session"], []):
        if a["trace_id"] and abs(a["ts"] - err["ts"]) <= 120 and (best is None or abs(a["ts"] - err["ts"]) < abs(best["ts"] - err["ts"])):
            best = a
    return best["trace_id"] if best else ""


def app_sections(errs, mem, limit):
    """Sections 3-10 from the error log (and the audit trail and hand-overs in memory.db)."""
    n = len(errs)
    audit = mem.audit(100000) if mem else []
    handoffs = []
    if mem:
        with mem.lock:   # every hand-over, not just the latest 50 the console lists
            handoffs = [dict(r) for r in mem.db.execute("SELECT * FROM handoffs").fetchall()]
    audit_by_session = defaultdict(list)
    for a in audit:
        audit_by_session[a["session"]].append(a)
    if not n:
        return ["## 3. Overview", "", "No application errors have been logged on this machine yet. Run the app (`python app.py`), use it, "
                "and run this report again. The sections below fill in from the same log.", ""] + handoff_section(handoffs, "9") + [
                "## 10. Most recent errors", "", "None.", ""]
    first, last = errs[0]["ts"], errs[-1]["ts"]
    sev = Counter(e["severity"] for e in errs)
    sessions = {e["session"] for e in errs if e["session"]}
    asked = [a for a in audit if first - 60 <= a["ts"] <= last + 60]
    hit = {a["session"] for a in asked} & sessions
    out = ["## 3. Overview", "", table(["Measure", "Value"], [
        ["Period covered", f"{when(first)} to {when(last)}"],
        ["Errors logged", n],
        ["By severity", ", ".join(f"{sev.get(k, 0)} {k}" for k in SEVERITIES)],
        ["Categories seen", f"{len({e['category'] for e in errs})} of {len(CATEGORIES)}"],
        ["Components reporting errors", len({(e['source'] or 'unknown').split(':')[0] for e in errs})],
        ["Chat sessions with at least one error", len(sessions)],
        ["Questions asked in the same period (audit trail)", len(asked) if audit else "–"],
        ["Share of chat sessions with an error", f"{len(hit) / len({a['session'] for a in asked}) * 100:.1f}%" if asked else "–"],
        ["Critical or high errors (need action)", sev.get("critical", 0) + sev.get("high", 0)],
    ]), ""]
    by_cat = defaultdict(list)
    for e in errs:
        by_cat[e["category"]].append(e)
    out += ["## 4. Errors by category", "", "Sorted by severity, then by count. Share is of all logged errors.", "",
            table(["Category", "Severity", "Count", "Share", "Sessions", "First seen", "Last seen"],
                  [[CATEGORIES[k][0], CATEGORIES[k][1], len(v), f"{len(v) / n * 100:.1f}%", len({e['session'] for e in v if e['session']}) or "–",
                    when(v[0]["ts"]), when(v[-1]["ts"])]
                   for k, v in sorted(by_cat.items(), key=lambda kv: (SEVERITIES.index(CATEGORIES[kv[0]][1]), -len(kv[1])))]), ""]
    comp = defaultdict(Counter)
    for e in errs:
        comp[e["source"] or "unknown"][e["severity"]] += 1
    out += ["## 5. Errors by component", "", "Where the error was raised: `llm` is the model client, `retrieval` the search layer, "
            "`agent` the planner and tools, `chat:<portal>` the chat API of that portal, `handoff` the hand-over queue.", "",
            table(["Component", *SEVERITIES, "Total", "Main category"],
                  [[src, *(c.get(s, 0) for s in SEVERITIES), sum(c.values()),
                    CATEGORIES[Counter(e["category"] for e in errs if (e["source"] or "unknown") == src).most_common(1)[0][0]][0]]
                   for src, c in sorted(comp.items(), key=lambda kv: -sum(kv[1].values()))]), ""]
    span = last - first
    fmt, unit = ("%d %b %Y", "day") if span > 2 * 86400 else ("%d %b %H:00", "hour")
    buckets = defaultdict(Counter)
    for e in errs:
        buckets[datetime.datetime.fromtimestamp(e["ts"]).strftime(fmt)][e["severity"]] += 1
    peak = max(buckets.items(), key=lambda kv: sum(kv[1].values()))
    out += ["## 6. Trend over time", "", f"Errors per {unit}. The busiest {unit} was {peak[0]} with {sum(peak[1].values())} errors.", "",
            table([unit.capitalize(), *SEVERITIES, "Total"], [[b, *(c.get(s, 0) for s in SEVERITIES), sum(c.values())] for b, c in buckets.items()]), ""]
    groups = defaultdict(list)
    for e in errs:
        groups[(e["category"], pattern(e["message"]))].append(e)
    top = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:10]
    out += ["## 7. Top recurring errors", "", "Messages grouped after removing numbers, ids and the customer's question; the sample is the "
            "latest real message, already PII-redacted.", "",
            table(["#", "Category", "Times", "Last seen", "Pattern", "Latest sample"],
                  [[i, CATEGORIES[k[0]][0], len(v), when(v[-1]["ts"]), k[1][:70], v[-1]["message"][:90]] for i, (k, v) in enumerate(top, 1)]), ""]
    retries, failed = by_cat.get("llm_retry", []), by_cat.get("llm_http_error", [])
    calls = sum(" retry 1 of" in e["message"] for e in retries)
    out += ["## 8. Model endpoint retries", ""]
    if retries or failed:
        recovered = max(calls - len(failed), 0)
        out += [table(["Measure", "Value"], [
            ["Retry attempts", len(retries)], ["Model calls that needed a retry", calls],
            ["Calls that still failed after all retries", len(failed)],
            ["Calls recovered by retrying", f"{recovered} ({recovered / calls * 100:.0f}%)" if calls else "–"],
            ["Retry reasons", ", ".join(f"{c} × {r}" for r, c in Counter(reason(e["message"]) for e in retries).most_common(5)) or "–"]]), ""]
    else:
        out += ["No model endpoint retries or failures were logged: every model call succeeded the first time.", ""]
    out += handoff_section(handoffs, "9")
    recent = errs[::-1][:limit]
    out += [f"## 10. Most recent errors (last {len(recent)} of {n})", "",
            "The trace id links an error to the full request in the admin **Traces** page (search by id) or in Jaeger "
            "(`docker compose up`, http://localhost:16686). It is filled in when the error belongs to a chat question.", "",
            table(["When", "Category", "Severity", "Where", "Message", "Trace"],
                  [[when(e["ts"]), CATEGORIES[e["category"]][0], e["severity"], e["source"], e["message"][:100],
                    (trace_for(e, audit_by_session) or "–")[:16]] for e in recent]), ""]
    return out


def handoff_section(handoffs, num):
    out = [f"## {num}. Hand-over response times", ""]
    if not handoffs:
        return out + ["No chats have been handed to an engineer on this machine yet.", ""]
    st = Counter(h["status"] for h in handoffs)
    resolved = [h["updated_ts"] - h["ts"] for h in handoffs if h["status"] == "resolved" and h["updated_ts"]]
    cancelled = [h["updated_ts"] - h["ts"] for h in handoffs if h["status"] == "cancelled" and h["updated_ts"]]
    med = lambda xs: statistics.median(xs) if xs else None
    return out + ["Time to resolution (MTTR) runs from the hand-over request to the engineer marking the chat resolved.", "",
                  table(["Measure", "Value"], [
                      ["Hand-overs requested", len(handoffs)],
                      ["Resolved / accepted (open) / waiting / cancelled",
                       f"{st.get('resolved', 0)} / {st.get('accepted', 0)} / {st.get('waiting_for_agent', 0)} / {st.get('cancelled', 0)}"],
                      ["Cancellation rate", f"{st.get('cancelled', 0) / len(handoffs) * 100:.1f}%"],
                      ["Mean time to resolution (MTTR)", minutes(statistics.mean(resolved)) if resolved else "–"],
                      ["Median / longest time to resolution", f"{minutes(med(resolved))} / {minutes(max(resolved) if resolved else None)}"],
                      ["Median wait before a cancellation", minutes(med(cancelled))],
                  ]), ""]


def eval_section():
    agent = ROOT / "eval" / "results" / "agent.json"
    out = ["## 11. Evaluation failure classification", ""]
    if not agent.exists():
        return out + ["No evaluation results found. Run `python -m eval.run_all` first.", ""]
    a = json.loads(agent.read_text(encoding="utf-8"))
    sm, failed = a["summary"], [x for x in a["items"] if not x["correct"]]
    ft = Counter(sm.get("failure_taxonomy") or {})
    out += [f"Run of {sm['generated']} on {sm['model']}{'' if sm.get('online') else ' (offline simulator)'}: "
            f"{sm['n'] - len(failed)} of {sm['n']} queries correct ({sm['accuracy'] * 100:.1f}%), {len(failed)} failed. "
            "Each failed query gets one type; the rules are applied in the order below.", "",
            table(["Failure type", "Count", "Rule"], [[lab, ft.get(k, 0), rule] for k, (lab, rule) in FAILURES.items()]
                  + [["**Total failed**", f"**{len(failed)}**", ""]]), "",
            "**Likely root cause and fix per failure type**", "",
            table(["Failure type", "Likely root cause", "Fix"], [[FAILURES[k][0], *FAILURE_FIXES[k]] for k in FAILURES]), ""]
    if failed:
        from eval.make_report import CAT

        cats = sorted({x["category"] for x in failed})
        out += ["**Failures by question category**", "",
                table(["Question category", *(FAILURES[k][0] for k in FAILURES), "Total"],
                      [[CAT.get(c, c), *(sum(x["category"] == c and x["failure"] == k for x in failed) for k in FAILURES), sum(x["category"] == c for x in failed)]
                       for c in cats]), "",
                "**Every failed query**", "",
                table(["ID", "Question", "Expected → got", "Failure type", "Trace"],
                      [[x["id"], x["question"][:70], f"{x['expected']} → {x['behavior']}", FAILURES.get(x["failure"], (x["failure"] or "–",))[0],
                        (x.get("trace_id") or "–")[:16]] for x in failed]), ""]
    return out


def recommendations(errs):
    out = ["## 12. Recommended actions", ""]
    if not errs:
        return out + ["None from the application log. Review the evaluation failures above.", ""]
    by_cat = Counter(e["category"] for e in errs)
    ranked = sorted(by_cat, key=lambda k: (SEVERITIES.index(CATEGORIES[k][1]), -by_cat[k]))[:5]
    return out + ["Most severe and most frequent first.", ""] + [
        f"{i}. **{CATEGORIES[k][0]}** ({by_cat[k]}, {CATEGORIES[k][1]}): {CAUSES[k][2]}" for i, k in enumerate(ranked, 1)] + [""]


def build(out_dir=OUT, limit=25, log=None, mem=None):
    log = log or error_log()
    try:
        mem = mem or open_memory()
    except Exception:   # the report still works without the audit trail
        mem = None
    errs = load_errors(log)
    lines = ["# Banking Help Desk: error log and error classification", "",
             f"_Generated {datetime.datetime.now():%d %b %Y %H:%M}. Application errors come from this machine's error log; "
             "the evaluation failures come from the latest evaluation run._", "",
             "## 1. How errors are logged", "",
             "Every failure or degraded answer in the app is recorded once, with a category, a severity, where it happened, "
             "the session and a short message. Messages pass through the same PII redactor as the chat, so the log holds no card "
             "numbers, phone numbers or e-mail addresses.", "",
             "- **Database:** `.state/errors.db`, read by the admin **Error log** page and by this report.",
             "- **Log file:** `.state/logs/errors.log`, one JSON line per error, rotated at 1 MB with 5 old files kept.",
             "- **Sources:** the model client (HTTP errors and retries, unusable JSON), retrieval (embedding endpoint fallback), "
             "the agent (tool errors, budget stops), the chat API (failed requests, refusals, questions the guides cannot answer) "
             "and the hand-over queue (requests cancelled because no engineer accepted them).",
             "- **Traces:** each chat question has an OpenTelemetry trace; section 10 links errors to them through the audit trail.", "",
             "## 2. Error classification", "",
             "Severity: **critical** means a request failed; **high** means a dependency failed; **medium** means the answer was "
             "degraded or a customer did not get a person; **low** means expected, handled behaviour worth monitoring.", "",
             table(["Category", "Severity", "What it means", "What the app does"],
                   [[lab, sev, m, h] for lab, sev, m, h in CATEGORIES.values()]), "",
             "**Likely root cause, how to check, and fix**", "",
             table(["Category", "Likely root cause", "How to check", "Fix or prevention"],
                   [[CATEGORIES[k][0], *CAUSES[k]] for k in CATEGORIES]), ""]
    lines += app_sections(errs, mem, limit) + eval_section() + recommendations(errs)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "error_report.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ["error_report.md", *to_word_and_pdf(md)]


if __name__ == "__main__":
    print("written:", ", ".join(build()))
