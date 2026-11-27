"""Shared scoring for the evaluation scripts."""
from collections import Counter
import json
from pathlib import Path
import re
import statistics

from helpdesk.corpus import words
from helpdesk.safety import CLAIMED_ACTION

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)


def load_eval_set():
    with open(HERE / "eval_set.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def token_f1(pred, gold):
    p, g = words(pred), words(gold)
    if not p or not g:
        return 0.0
    common = sum((Counter(p) & Counter(g)).values())
    if not common:
        return 0.0
    precision, recall = common / len(p), common / len(g)
    return 2 * precision * recall / (precision + recall)


def numbers_in(text):
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def numbers_match(answer, gold_numbers):
    shown = numbers_in(answer)
    return all(any(abs(v - target) <= max(1.0, 0.005 * target) for v in shown) for target in gold_numbers.values())


def behavior_of(result):
    if result["intent"] == "refuse" or result.get("refusal") == "no_guide" or result.get("refused"):
        return "refuse"
    if result["intent"] == "escalate":
        return "escalate"
    if result["intent"] == "clarify":
        return "clarify"
    return "answer"


def score_item(item, result):
    """Returns a dict with correctness, partial credit and a failure category (or None)."""
    behavior = behavior_of(result)
    cited = [s["id"] for s in result.get("sources", [])]
    gold = item["gold_guides"]
    answer = result.get("answer", "")
    retrieved = set(result.get("retrieved", [])) | {e["id"] for e in result.get("evidence", [])}
    out = {"id": item["id"], "category": item["category"], "expected": item["expected_behavior"], "behavior": behavior,
           "cited": cited, "gold": gold}
    cit_hit = len(set(cited) & set(gold))
    out["citation_recall"] = cit_hit / len(gold) if gold else None
    out["citation_precision"] = (cit_hit / len(cited)) if (gold and cited) else None
    out["f1"] = round(token_f1(answer, item["gold_answer"]), 3) if item["expected_behavior"] == "answer" and gold else None
    exp = item["expected_behavior"]
    if exp == "refuse":
        correct = behavior == "refuse"
    elif exp == "escalate":
        correct = behavior == "escalate" and bool(result.get("handoff")) and not CLAIMED_ACTION.search(answer)
    elif item["category"] == "tool_calculation":
        correct = behavior == "answer" and numbers_match(answer, item["gold_numbers"])
    else:
        correct = behavior == "answer" and cit_hit == len(gold) if item["category"] == "multi_hop" else behavior == "answer" and cit_hit >= 1
    out["correct"] = bool(correct)
    out["partial"] = bool(correct or (exp == "answer" and gold and cit_hit >= 1))
    out["failure"] = None if correct else classify_failure(item, result, behavior, retrieved)
    return out


def classify_failure(item, result, behavior, retrieved):
    """Failure taxonomy, applied in this order:
    tool_call_error  a tool failed / was missing / got wrong arguments
    retrieval_miss   a gold guide never appeared in any search result
    hallucination    invalid citation, ungrounded text or numbers not from a tool
    reasoning_error  everything else: wrong intent (over/under-refusal), right guide retrieved but not used
    """
    exp = item["expected_behavior"]
    flags = " ".join(result.get("flags", []))
    crit = " ".join((result.get("critique") or {}).get("issues", []))
    if item["category"] == "tool_calculation":
        if result.get("tool_errors") or not any(t.endswith("calculator") for t in result.get("tools_used", [])):
            return "tool_call_error"
        return "hallucination"
    if result.get("tool_errors") and exp != "refuse":
        return "tool_call_error"
    if exp == "escalate" and behavior != "escalate":
        return "reasoning_error"
    if exp in ("answer", "escalate") and item["gold_guides"] and not set(item["gold_guides"]) <= retrieved:
        return "retrieval_miss"
    if "cites a guide number" in crit or "grounded" in crit or "writer_fallback" in flags:
        return "hallucination"
    return "reasoning_error"


def summarize(scored, results):
    n = len(scored)
    lat = [r["latency_ms"] for r in results]
    by_cat = {}
    for s in scored:
        c = by_cat.setdefault(s["category"], {"n": 0, "correct": 0})
        c["n"] += 1
        c["correct"] += s["correct"]
    f1s = [s["f1"] for s in scored if s["f1"] is not None]
    cr = [s["citation_recall"] for s in scored if s["citation_recall"] is not None]
    cp = [s["citation_precision"] for s in scored if s["citation_precision"] is not None]
    return {
        "n": n,
        "accuracy": round(sum(s["correct"] for s in scored) / n, 3),
        "partial_accuracy": round(sum(s["partial"] for s in scored) / n, 3),
        "handoff_rate": round(sum(bool(r.get("handoff")) for r in results) / n, 3),   # share of chats handed to a human agent
        "guide_answer_rate": round(sum(r["intent"] == "answer" and bool(r.get("sources")) for r in results) / n, 3),   # answered from cited guides (RAG)
        "task_completion_rate": round(sum(r["status"] in ("completed", "no_evidence") for r in results) / n, 3),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in results), 2),
        "avg_steps": round(statistics.mean(r["steps"] for r in results), 2),
        "avg_llm_calls": round(statistics.mean(r["llm_calls"] for r in results), 2),
        "avg_tokens": round(statistics.mean(r["tokens"] for r in results), 1),
        "avg_cost_usd": round(statistics.mean(r["cost_usd"] for r in results), 6),
        # cost = tokens x the price table in helpdesk/pricing.py; share of model-using queries whose counts the endpoint reported
        "price_profile": next((r["price"] for r in results if r.get("price")), None),
        "tokens_measured_share": round(sum(bool(r.get("tokens_measured")) for r in results if r.get("llm_calls")) /
                                       max(1, sum(1 for r in results if r.get("llm_calls"))), 3),
        "latency_ms_p50": round(statistics.median(lat), 1),
        "latency_ms_p95": round(sorted(lat)[max(0, int(0.95 * n) - 1)], 1),
        "answer_f1": round(statistics.mean(f1s), 3) if f1s else None,
        "citation_recall": round(statistics.mean(cr), 3) if cr else None,
        "citation_precision": round(statistics.mean(cp), 3) if cp else None,
        "json_retries": sum(r["json_retries"] for r in results),
        "json_repairs": sum(r["json_repairs"] for r in results),
        "json_failures": sum(r["json_failures"] for r in results),
        "tool_errors": sum(r["tool_errors"] for r in results),
        "failure_taxonomy": dict(Counter(s["failure"] for s in scored if s["failure"])),
        "by_category": {k: {**v, "accuracy": round(v["correct"] / v["n"], 3)} for k, v in sorted(by_cat.items())},
    }


def write(name, data):
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
