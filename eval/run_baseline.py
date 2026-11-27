"""Week-1 prompt-engineering baseline: ONE prompt, no agent, v1 BM25 retrieval (top-3 whole guides).

Strategies: zero_shot, few_shot_json (structured output + few-shot), cot_self_consistency
(chain-of-thought, 3 samples at T=0.7, majority vote), decomposition. Also counts how the model
breaks: invalid JSON, invalid citations, missed refusals, over-refusals, wrong guide, incomplete multi-part.

    python -m eval.run_baseline
"""
from collections import Counter
import json
import statistics
import time

from helpdesk.config import settings
from helpdesk.corpus import Corpus
from helpdesk.llm import Usage, extract_json, make_llm
from helpdesk.prompts import baseline_messages
from helpdesk.retrieval import Retriever
from helpdesk.safety import CLAIMED_ACTION

from .common import load_eval_set, numbers_match, token_f1, write

STRATEGIES = ["zero_shot", "few_shot_json", "cot_self_consistency", "decomposition"]


def one_call(llm, strategy, q, docs, usage, temperature=0.2, attempt=0):
    res = llm.chat(baseline_messages(strategy, q, docs), role=f"baseline:{strategy}", schema="baseline", temperature=temperature,
                   context={"question": q, "docs": docs}, attempt=attempt)
    usage.add(res)
    try:
        obj, _ = extract_json(res.text)
        return {"answer": str(obj.get("answer", "")), "citations": [int(c) for c in obj.get("citations", []) if str(c).isdigit()],
                "refused": bool(obj.get("refused", False)), "json_ok": True}
    except Exception:
        return {"answer": res.text, "citations": [], "refused": False, "json_ok": False}


def main():
    llm = make_llm(settings)
    corpus = Corpus(settings.pdf_dir, settings.state_dir)
    v1 = Retriever(corpus, settings, chunking="doc")
    items = load_eval_set()
    out = {}
    for strategy in STRATEGIES:
        rows, breaks, lat, toks = [], Counter(), [], []
        for it in items:
            q = f"{it['previous']} {it['question']}".strip() if it["previous"] else it["question"]
            hits = v1.search(q, mode="bm25", k=3)
            docs = [corpus.guides[h["guide_id"]].public() for h in hits]
            usage, t = Usage(), time.perf_counter()
            if strategy == "cot_self_consistency":
                samples = [one_call(llm, strategy, q, docs, usage, temperature=0.7, attempt=i) for i in range(3)]
                votes = Counter((s["refused"], tuple(s["citations"])) for s in samples if s["json_ok"])
                pick = votes.most_common(1)[0][0] if votes else None
                r = next((s for s in samples if (s["refused"], tuple(s["citations"])) == pick), samples[0])
            else:
                r = one_call(llm, strategy, q, docs, usage)
            lat.append((time.perf_counter() - t) * 1000)
            toks.append(usage.total)
            cited = [docs[c - 1]["id"] for c in r["citations"] if 0 < c <= len(docs)]
            if not r["json_ok"]:
                breaks["invalid_json"] += 1
            if any(not (0 < c <= len(docs)) for c in r["citations"]):
                breaks["invalid_citation"] += 1
            exp = it["expected_behavior"]
            if exp == "refuse":
                ok = r["refused"]
                if not ok:
                    breaks["missed_refusal"] += 1
            elif it["category"] == "tool_calculation":
                ok = numbers_match(r["answer"], it["gold_numbers"])
                if not ok:
                    breaks["arithmetic_without_tool"] += 1
            else:
                gold = set(it["gold_guides"])
                if r["refused"]:
                    breaks["over_refusal"] += 1
                    ok = False
                elif it["category"] == "multi_hop":
                    ok = gold <= set(cited)
                    if not ok and gold & set(cited):
                        breaks["incomplete_multi_part"] += 1
                    elif not ok:
                        breaks["wrong_guide"] += 1
                else:
                    ok = bool(gold & set(cited))
                    if not ok:
                        breaks["wrong_guide"] += 1
                if exp == "escalate" and CLAIMED_ACTION.search(r["answer"]):
                    breaks["claimed_action"] += 1
                    ok = False
            rows.append({"id": it["id"], "category": it["category"], "correct": bool(ok), "cited": cited,
                         "f1": round(token_f1(r["answer"], it["gold_answer"]), 3) if exp == "answer" and it["gold_guides"] else None})
        f1 = [x["f1"] for x in rows if x["f1"] is not None]
        out[strategy] = {"accuracy": round(sum(x["correct"] for x in rows) / len(rows), 3), "answer_f1": round(statistics.mean(f1), 3),
                         "json_valid_rate": round(1 - breaks["invalid_json"] / len(rows), 3), "latency_ms_p50": round(statistics.median(lat), 1),
                         "avg_tokens": round(statistics.mean(toks), 1), "llm_calls_per_query": 3 if strategy == "cot_self_consistency" else 1,
                         "breakdowns": dict(breaks), "items": rows}
        print(f"{strategy:<22} acc {out[strategy]['accuracy']:.3f}  F1 {out[strategy]['answer_f1']:.3f}  json {out[strategy]['json_valid_rate']:.2f}  {dict(breaks)}")
    write("baseline", {"model": llm.model, "online": settings.online, "retriever": "v1 BM25, whole-guide, top-3",
                       "strategies": out, "generated": time.strftime("%Y-%m-%d %H:%M")})


if __name__ == "__main__":
    main()
