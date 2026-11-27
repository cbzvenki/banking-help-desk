"""End-to-end agent evaluation against the frozen evaluation set.

    python -m eval.run_agent                 # uses LLM_BASE_URL if set, else offline simulator
    python -m eval.run_agent --fault-rate 0.3   # stress JSON guard with injected malformed outputs (offline)
"""
import argparse
import time
import uuid

from helpdesk import Services
from helpdesk.config import settings
from helpdesk.llm import Usage, call_json
from helpdesk.prompts import judge_messages

from .common import load_eval_set, score_item, summarize, write


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fault-rate", type=float, default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name", default="agent")
    ap.add_argument("--judge", action="store_true", help="LLM-as-judge scores (needs the endpoint)")
    args = ap.parse_args()
    if args.fault_rate is not None:
        settings.sim_fault_rate = args.fault_rate
    svc = Services(settings)
    items = load_eval_set()[: args.limit or None]
    results, scored = [], []
    t0 = time.time()
    for item in items:
        session = f"eval-{uuid.uuid4().hex[:8]}"
        if item.get("previous"):
            svc.agent.run(item["previous"], session_id=session)       # real multi-turn: turn 1 then the follow-up
        try:
            r = svc.agent.run(item["question"], session_id=session)
        except Exception as error:   # a crash is a task-completion failure, not a harness failure
            r = {"intent": "error", "status": "crashed", "answer": str(error), "sources": [], "tool_calls": 0, "steps": 0,
                 "llm_calls": 0, "tokens": 0, "cost_usd": 0, "latency_ms": 0, "json_retries": 0, "json_repairs": 0,
                 "json_failures": 0, "tool_errors": 0, "flags": ["crash"], "trace_id": ""}
        s = score_item(item, r)
        if args.judge and settings.online and item["expected_behavior"] == "answer":
            usage = Usage()
            j, _ = call_json(svc.llm, judge_messages(item["question"], item["gold_answer"], r["answer"]), "judge",
                             role="judge", usage=usage, retries=1, temperature=0)
            s["judge"] = j.model_dump() if j else None
        s.update({k: r.get(k) for k in ("latency_ms", "tool_calls", "steps", "tokens", "tokens_in", "tokens_out", "tokens_measured", "cost_usd", "trace_id", "status", "flags")})
        s["question"] = item["question"]
        s["answer"] = r["answer"][:600]
        results.append(r)
        scored.append(s)
        mark = "✓" if s["correct"] else "✗"
        print(f"{mark} {item['id']} {item['category']:<18} {s['behavior']:<8} {s['failure'] or '':<16} {item['question'][:60]}")
    summary = summarize(scored, results)
    judged = [s["judge"] for s in scored if s.get("judge")]
    if judged:
        summary["judge_correctness"] = round(sum(j["correctness"] for j in judged) / len(judged), 2)
        summary["judge_groundedness"] = round(sum(j["groundedness"] for j in judged) / len(judged), 2)
    summary.update({"model": svc.llm.model, "online": settings.online, "fault_rate": settings.sim_fault_rate,
                    "retrieval_mode": settings.retrieval_mode, "chunking": settings.chunking,
                    "wall_seconds": round(time.time() - t0, 1), "generated": time.strftime("%Y-%m-%d %H:%M")})
    write(args.name, {"summary": summary, "items": scored})
    print({k: v for k, v in summary.items() if k not in ("by_category",)})


if __name__ == "__main__":
    main()
