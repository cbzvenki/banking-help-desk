"""Retrieval-only evaluation (measured separately from answer quality).

Grid: 4 chunking strategies x 5 retrieval modes (bm25, dense, hybrid, hybrid + feature rerank,
hybrid + cross-encoder rerank). Metrics: recall@1/3/5/10, MRR, nDCG@5 on every
eval item that has gold guides (single, follow-up, multi-hop, HITL).
The cross-encoder row needs the optional model (pip install -r requirements-rerank.txt and internet
access to Hugging Face, or RERANK_MODEL_DIR). Without it that row is recorded as skipped, never as
a copy of the feature-reranker numbers.

    python -m eval.run_retrieval
"""
import time

from helpdesk.config import settings
from helpdesk.corpus import Corpus
from helpdesk.retrieval import MODES, Retriever, mrr, ndcg_at_k, recall_at_k

from .common import load_eval_set, write

CHUNKINGS = ["doc", "section", "section_bare", "window"]


def main():
    corpus = Corpus(settings.pdf_dir, settings.state_dir)
    items = [i for i in load_eval_set() if i["gold_guides"]]
    grid, per_query = [], {}
    for chunking in CHUNKINGS:
        t = time.perf_counter()
        r = Retriever(corpus, settings, chunking=chunking)
        build = time.perf_counter() - t
        for mode in MODES:
            if mode == "hybrid_ce" and not r.cross_encoder.available:
                grid.append({"chunking": chunking, "mode": mode, "skipped": True, "reason": r.cross_encoder.error})
                print(f"{chunking:<13} {mode:<14} skipped: cross-encoder unavailable ({(r.cross_encoder.error or '')[:120]})")
                continue
            rows, t = [], time.perf_counter()
            for it in items:
                q = f"{it['question']} {it['previous']}".strip()
                ranked = [h["guide_id"] for h in r.search(q, mode=mode, k=10, gate=False)]
                rows.append({"id": it["id"], "r1": recall_at_k(ranked, it["gold_guides"], 1), "r3": recall_at_k(ranked, it["gold_guides"], 3),
                             "r5": recall_at_k(ranked, it["gold_guides"], 5), "r10": recall_at_k(ranked, it["gold_guides"], 10),
                             "mrr": mrr(ranked, it["gold_guides"]), "ndcg5": ndcg_at_k(ranked, it["gold_guides"], 5), "top": ranked[:5]})
            ms = (time.perf_counter() - t) * 1000 / len(items)
            agg = {k: round(sum(x[k] for x in rows) / len(rows), 3) for k in ("r1", "r3", "r5", "r10", "mrr", "ndcg5")}
            grid.append({"chunking": chunking, "mode": mode, "chunks": len(r.chunks), "index_build_s": round(build, 2),
                         "ms_per_query": round(ms, 2), **agg})
            per_query[f"{chunking}/{mode}"] = rows
            print(f"{chunking:<13} {mode:<14} R@1 {agg['r1']:.3f}  R@3 {agg['r3']:.3f}  R@5 {agg['r5']:.3f}  R@10 {agg['r10']:.3f}  MRR {agg['mrr']:.3f}  nDCG@5 {agg['ndcg5']:.3f}  {ms:.1f} ms")
    measured = [g for g in grid if not g.get("skipped")]
    best = max(measured, key=lambda g: (g["r5"], g["mrr"]))
    ce = r.cross_encoder
    write("retrieval", {"n_queries": len(items), "embedder": "remote:" + settings.embed_model if settings.embed_model else "local-lsa-256",
                        "cross_encoder": {"model": ce.model_name, "available": ce.error is None, "error": ce.error},
                        "grid": grid, "best": best, "per_query": per_query, "generated": time.strftime("%Y-%m-%d %H:%M")})
    print("best:", best)


if __name__ == "__main__":
    main()
