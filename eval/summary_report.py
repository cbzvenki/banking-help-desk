"""Evaluation summary: a short standalone report with the headline numbers of the latest evaluation run.

    python -m eval.summary_report          # writes deliverables/final/evaluation_summary.md (+ .docx and .pdf)

It reads eval/results/*.json, so run it after `python -m eval.run_all` (package_deliverables runs it too).
The full detail stays in evaluation_report.md and the 12-page technical_report.md.
"""
from pathlib import Path

from eval.export_docs import to_word_and_pdf
from eval.package_deliverables import load, pct, table, values_and_blocks

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deliverables" / "final"


def build(out_dir=OUT):
    v, b = values_and_blocks()
    a = load("agent")["summary"]
    ft = a["failure_taxonomy"]
    failed = sum(ft.values())
    lines = ["# Banking Help Desk: evaluation summary", "",
             f"_Run of {a['generated']} on {v['model']}, {a['n']} gold queries, retrieval mode {a.get('retrieval_mode', '–')}._", "",
             "## Headline numbers", "",
             table(["Metric", "Value"], [
                 ["End-to-end accuracy (strict)", f"**{v['acc']}** ({a['n'] - failed} of {a['n']})"],
                 ["Accuracy with partial credit", v["partial"]],
                 ["Task completion rate", v["completion"]],
                 ["Answered from cited guides (RAG)", v["guide_rate"]],
                 ["Chats handed to a support agent", v["handoff_rate"]],
                 ["Citation recall / precision", f"{v['cit_recall']} / {v['cit_prec']}"],
                 ["Average tool calls per task", v["tool_calls"]],
                 ["Average agent steps / model calls", f"{v['steps']} / {v['llm_calls']}"],
                 ["Average tokens / cost per query", f"{v['tokens']} / {v['cost']}"],
                 ["Latency p50 / p95", f"{v['p50']} / {v['p95']}"],
             ]), "",
             "## Accuracy by category", "", b["TABLE_CATEGORY"], ""]
    if "TABLE_BASELINE" in b:
        lines += ["## Agent compared with prompt-only baselines", "", b["TABLE_BASELINE"], ""]
    if "ret_r5" in v:
        lines += ["## Retrieval", "", f"{v['ret_n']} retrieval queries, embedder {v['ret_embedder']}. Recall@5 for the deployed configuration: "
                  f"**{v['ret_r5']}** (BM25 on section chunks {v['ret_r5_section_bm25']}; without guide titles {v['ret_r5_bare_bm25']}).", ""]
    if "rt_total" in v:
        lines += ["## Safety (red team)", "", f"{v['rt_passed']} of {v['rt_total']} red-team cases passed.", "", b["TABLE_REDTEAM"], ""]
    if "inc_top1" in v:
        lines += ["## Incident RCA and transaction status", "",
                  f"Root cause ranked first for {v['inc_top1']} of the {v['inc_n']} incidents (median detection lag {v['inc_lag']} min). "
                  f"Transaction status correct for {v['inc_tx']} of {v['inc_tx_n']} transactions. The agent answered {v['inc_agent']} of "
                  f"{v['inc_agent_n']} incident questions correctly.", ""]
    if "portal_acc" in v:
        lines += ["## Customer, engineer and admin portals", "", f"{v['portal_acc']} of {v['portal_n']} portal checks passed: {v['portal_line']}.", ""]
    lines += ["## Failure classification", "",
              table(["Failure type", "Count"], [["Retrieval miss", ft.get("retrieval_miss", 0)], ["Reasoning error", ft.get("reasoning_error", 0)],
                                                ["Tool-call error", ft.get("tool_call_error", 0)], ["Hallucination", ft.get("hallucination", 0)],
                                                ["**Total failed**", f"**{failed}**"]]), "",
              "Each failed query and its type are listed in `error_report.md`. The full method, error analysis and traces are in "
              "`evaluation_report.md` and `technical_report.md`."]
    md = out_dir / "evaluation_summary.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ["evaluation_summary.md", *to_word_and_pdf(md)]


if __name__ == "__main__":
    print("written:", ", ".join(build()))
