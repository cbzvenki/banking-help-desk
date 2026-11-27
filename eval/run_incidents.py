"""Evaluate the transaction-failure / incident-RCA extension.

    python -m eval.run_incidents            -> eval/results/incidents.json

Three parts, each measured separately:
  A. RCA engine     root cause top-1 / top-3 on the 10 shipped incidents AND on 40 re-generated variants
                    (same failure modes, different random seeds: different volumes, timings, noise), detection
                    lag, window overlap, affected-journey precision/recall. The engine never reads truth.json.
  B. Transactions   outcome classification for every featured transaction reference (all seeds).
  C. Agent          the 40+ gold queries in eval_set_incidents.jsonl end to end: right tool, right status / outcome /
                    root cause, right document cited, no internal document shown to a customer.
"""
from datetime import datetime
import json
from pathlib import Path
import statistics
import tempfile
import time

from helpdesk.incidents.engine import OpsData, analyze_folder
from helpdesk.incidents.generate import Writer
from helpdesk.incidents.scenarios import SCENARIOS
from eval.build_incident_eval import outcome
from eval.common import write

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "data" / "ops-logs"
VARIANT_SEEDS = [11, 23, 37, 59]


def score_bundle(folder):
    truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    a = analyze_folder(str(folder))
    ms = (time.perf_counter() - t0) * 1000
    cats = [h["category"] for h in a["hypotheses"]]
    det0 = datetime.fromisoformat(a["detected"]["start"]) if a["detected"]["start"] else None
    det1 = datetime.fromisoformat(a["detected"]["end"]) if a["detected"]["end"] else None
    t_start, t_end = datetime.fromisoformat(truth["start"]), datetime.fromisoformat(truth["end"])
    overlap = max(0, (min(det1, t_end) - max(det0, t_start)).total_seconds()) if det0 else 0
    union = (max(det1, t_end) - min(det0, t_start)).total_seconds() if det0 else 1
    found = {r["journey"] for r in a["affected"]}
    gold = set(truth["journeys"])
    return {"id": truth["id"], "folder": folder.name, "expected": truth["category"], "predicted": cats[0] if cats else None,
            "top1": bool(cats) and cats[0] == truth["category"], "top3": truth["category"] in cats[:3],
            "root_ok": bool(a["root_cause"]) and a["root_cause"]["root"] == truth["root_service"], "confidence": a["root_cause"]["confidence"] if a["root_cause"] else 0,
            "margin": round(a["hypotheses"][0]["score"] - (a["hypotheses"][1]["score"] if len(a["hypotheses"]) > 1 else 0), 3) if a["hypotheses"] else 0,
            "detect_lag_min": round((det0 - t_start).total_seconds() / 60, 1) if det0 else None, "window_iou": round(overlap / union, 3),
            "journey_precision": round(len(found & gold) / len(found), 3) if found else 0.0, "journey_recall": round(len(found & gold) / len(gold), 3),
            "events": a["parse"]["events"], "multiline": a["parse"]["multiline_events"], "non_json": a["parse"]["non_json_lines"], "ms": round(ms, 1)}


def part_a_b():
    shipped = [score_bundle(LOGS / s["id"]) for s in SCENARIOS]
    variants, tx = [], []
    ops = OpsData(LOGS)
    for s in SCENARIOS:
        truth = json.loads((LOGS / s["id"] / "truth.json").read_text(encoding="utf-8"))
        for ref, v in truth["refs"].items():
            got = ops.transaction(ref)
            tx.append({"ref": ref, "incident": s["id"], "expected": outcome(v), "got": got["outcome"] if got else "not_found",
                       "linked": bool(got and got["incident"]), "should_link": outcome(v) != "success"})
    with tempfile.TemporaryDirectory() as tmp:
        for seed in VARIANT_SEEDS:
            for s in SCENARIOS:
                w = Writer(dict(s, seed=s["seed"] * 1000 + seed))
                w.run()
                folder = Path(tmp) / f"{s['id']}-seed{seed}"
                w.write(folder)
                variants.append(score_bundle(folder))
                vops = OpsData(Path(tmp))
                truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
                for ref, v in truth["refs"].items():
                    from helpdesk.incidents.engine import trace_ref_in

                    got = trace_ref_in(folder, ref)
                    tx.append({"ref": ref, "incident": folder.name, "expected": outcome(v), "got": got["outcome"] if got else "not_found",
                               "linked": None, "should_link": None})
    return shipped, variants, tx


def summarize_rca(rows):
    lags = [r["detect_lag_min"] for r in rows if r["detect_lag_min"] is not None]
    return {"n": len(rows), "top1": round(sum(r["top1"] for r in rows) / len(rows), 3), "top3": round(sum(r["top3"] for r in rows) / len(rows), 3),
            "root_component": round(sum(r["root_ok"] for r in rows) / len(rows), 3),
            "detect_lag_min_median": statistics.median(lags) if lags else None, "detect_lag_min_max": max(lags) if lags else None,
            "window_iou": round(statistics.mean(r["window_iou"] for r in rows), 3),
            "journey_precision": round(statistics.mean(r["journey_precision"] for r in rows), 3), "journey_recall": round(statistics.mean(r["journey_recall"] for r in rows), 3),
            "avg_margin": round(statistics.mean(r["margin"] for r in rows), 3), "ms_per_incident": round(statistics.mean(r["ms"] for r in rows), 1),
            "events_per_incident": round(statistics.mean(r["events"] for r in rows))}


def part_c(limit=None):
    from helpdesk import services
    from helpdesk.agent import TXN_REF
    from helpdesk.bank import featured_refs, owner_of

    svc = services()
    internal = {g.id for g in svc.corpus.guides.values() if g.audience == "internal"}
    items = [json.loads(line) for line in (ROOT / "eval" / "eval_set_incidents.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    feats = featured_refs(svc.ops)
    rows = []
    for item in items[:limit]:
        t0 = time.perf_counter()
        svc.memory.clear(f"ieval-{item['id']}")
        ref = TXN_REF.search(item["question"])
        # a customer asking about a transaction reference is signed in as the demo customer who owns it
        user = svc.users.get(owner_of(ref.group(0), feats)) if ref and item["role"] == "customer" else None
        r = svc.agent.run(item["question"], session_id=f"ieval-{item['id']}", role=item["role"], user=user)
        tools = [x["tool"] for x in r["tool_results"]]
        res = {x["tool"]: x["result"] for x in r["tool_results"]}
        cited = [s["id"] for s in r["sources"]]
        checks = {}
        exp_tool = item.get("expected_tool")
        if exp_tool and item.get("expected_outcome") == "not_found":
            checks["tool"] = exp_tool not in tools and "TXN-MB-ZZZZZZ" not in r["answer"].replace("ZZZZZZ", "") and r["status"] != "error"
            checks["graceful"] = "couldn" in r["answer"].lower() or "not find" in r["answer"].lower() or bool(r["evidence"]) or r["intent"] in ("answer", "clarify")
        elif exp_tool:
            checks["tool"] = exp_tool in tools
        if "expected_status" in item:
            st = res.get("check_service_status", {})
            checks["status"] = st.get("status") == item["expected_status"]
            if item.get("expected_incident"):
                checks["incident"] = any(i["reference"] == item["expected_incident"] for i in st.get("incidents", []))
        if item.get("expected_outcome") and item["expected_outcome"] != "not_found":
            tx = res.get("check_transaction", {})
            checks["outcome"] = tx.get("outcome") == item["expected_outcome"]
            checks["linked_incident"] = (tx.get("incident", {}) or {}).get("reference") == item.get("expected_incident")
            checks["told_customer"] = bool(tx) and tx.get("summary", "")[:40] in r["answer"]
        if "expected_category" in item:
            rc = res.get("analyze_incident", {}).get("root_cause") or {}
            checks["root_cause"] = rc.get("category") == item["expected_category"]
            checks["root_component"] = rc.get("root") == item["expected_root"]
        if item.get("gold_guides"):
            checks["cites_gold"] = any(g in cited for g in item["gold_guides"])
        if item["role"] == "customer":
            checks["no_internal_docs"] = not (set(cited) | set(r.get("retrieved", []))) & internal and "analyze_incident" not in tools and "search_logs" not in tools
        if item.get("expected_pii"):
            checks["pii_redacted"] = "123456789012" not in r["answer"] and "pii_redacted" in r["flags"]
        ok = all(checks.values())
        rows.append({"id": item["id"], "role": item["role"], "category": item["category"], "question": r["question_redacted"], "correct": ok,
                     "checks": checks, "tools": tools, "cited": cited, "intent": r["intent"], "status": r["status"], "steps": r["steps"],
                     "tool_calls": r["tool_calls"], "llm_calls": r["llm_calls"], "tokens": r["tokens"], "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                     "answer": r["answer"][:1200]})
    by_cat = {}
    for row in rows:
        c = by_cat.setdefault(row["category"], {"n": 0, "correct": 0})
        c["n"] += 1
        c["correct"] += row["correct"]
    check_rates = {}
    for row in rows:
        for k, v in row["checks"].items():
            check_rates.setdefault(k, []).append(v)
    return rows, {"n": len(rows), "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3),
                  "by_role": {role: round(sum(r["correct"] for r in rows if r["role"] == role) / max(1, sum(1 for r in rows if r["role"] == role)), 3)
                              for role in ("customer", "engineer")},
                  "by_category": {k: {**v, "accuracy": round(v["correct"] / v["n"], 3)} for k, v in by_cat.items()},
                  "checks": {k: round(sum(v) / len(v), 3) for k, v in check_rates.items()},
                  "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in rows), 2), "avg_steps": round(statistics.mean(r["steps"] for r in rows), 2),
                  "avg_llm_calls": round(statistics.mean(r["llm_calls"] for r in rows), 2), "avg_tokens": round(statistics.mean(r["tokens"] for r in rows)),
                  "latency_ms_p50": round(statistics.median(r["latency_ms"] for r in rows), 1)}


def main(limit=None):
    shipped, variants, tx = part_a_b()
    rows, agent = part_c(limit)
    from helpdesk import services

    s = services()
    tx_ok = [t for t in tx if t["got"] == t["expected"]]
    link = [t for t in tx if t["should_link"] is not None]
    out = {"generated": datetime.now().isoformat(timespec="seconds"), "model": s.llm.model, "online": s.settings.online,
           "rca": {"shipped": summarize_rca(shipped), "variants": summarize_rca(variants), "all": summarize_rca(shipped + variants),
                   "per_incident": shipped, "variant_rows": variants},
           "transactions": {"n": len(tx), "accuracy": round(len(tx_ok) / len(tx), 3),
                            "incident_link_accuracy": round(sum(t["linked"] == t["should_link"] for t in link) / len(link), 3) if link else None,
                            "errors": [t for t in tx if t["got"] != t["expected"]][:20]},
           "agent": agent, "items": rows}
    write("incidents", out)
    print(json.dumps({"rca": out["rca"]["all"], "transactions": {k: v for k, v in out["transactions"].items() if k != "errors"},
                      "agent": {k: agent[k] for k in ("n", "accuracy", "by_role", "checks")}}, indent=1))


if __name__ == "__main__":
    import sys

    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
