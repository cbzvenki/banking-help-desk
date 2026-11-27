"""Assemble deliverables/ (one folder per week + final) from the canonical docs, code and latest results.

    python -m eval.package_deliverables        # run automatically at the end of eval.run_all

Re-run it after the real Qwen3-8B evaluation: every results file, the evaluation report and the
technical report, the evaluation summary, the error report and the audit report (Markdown, Word and PDF, see eval/export_docs.py)
are regenerated.
"""
import json
from pathlib import Path
import re
import shutil

from helpdesk.config import settings
from eval import make_report
from eval.export_docs import to_word_and_pdf
from eval.submission import PAGE_BREAK, contents, heading_pages, headings

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "deliverables"
RES = ROOT / "eval" / "results"
DOCS = ROOT / "docs"
DATA = ROOT / "data"
REPORT_PAGES = 12          # the capstone brief asks for a 12-page technical report
FAILED_ROWS = 6            # failed queries listed in the technical report (all of them are in evaluation_report.md)
KB_INITIAL = 500           # guides in the original Banking Help Desk corpus, before any extension
REPORT_REFERENCE = DOCS / "report_reference.docx"   # submission styles for the technical report (eval/report_style.py)


def load(name):
    p = RES / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(v):
    return "–" if v is None else f"{v * 100:.1f}%"


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.copy2(src, dst)


def table(header, rows):
    # dashes in proportion to the longest cell: pandoc turns them into relative column widths in Word
    widths = [max(len(str(c)) for c in col) for col in zip(header, *rows)]
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "|".join("-" * max(6, min(w, 40)) for w in widths) + "|"]
                     + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def side_by_side(md_table):
    """Fold a long, narrow Markdown table into two halves next to each other, so it takes half the height."""
    lines = [l for l in md_table.strip().splitlines() if l.startswith("|")]
    if len(lines) < 6:
        return md_table
    cells = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines]
    head, rows = cells[0], cells[2:]
    half = (len(rows) + 1) // 2
    left, right = rows[:half], rows[half:] + [[""] * len(head)] * (half - len(rows[half:]))
    rest = "\n".join(l for l in md_table.strip().splitlines() if not l.startswith("|"))
    return table(head + head, [a + b for a, b in zip(left, right)]) + (("\n\n" + rest) if rest.strip() else "")


def values_and_blocks():
    agent, base, ret, faults, rt = (load(n) for n in ("agent", "baseline", "retrieval", "agent_faults", "redteam"))
    a = agent["summary"]
    v = {"model": a["model"] if a["online"] else "Qwen/Qwen3-8B (numbers below: offline simulator)",
         "generated": a["generated"], "acc": pct(a["accuracy"]), "partial": pct(a["partial_accuracy"]),
         "completion": pct(a["task_completion_rate"]), "handoff_rate": pct(a.get("handoff_rate")), "guide_rate": pct(a.get("guide_answer_rate")), "tool_calls": f"{a['avg_tool_calls']:.2f}", "steps": a["avg_steps"],
         "llm_calls": a["avg_llm_calls"], "tokens": f"{a['avg_tokens']:,.0f}", "cost": f"${a['avg_cost_usd']:.5f}",
         "p50": f"{a['latency_ms_p50']:,.0f} ms", "p95": f"{a['latency_ms_p95']:,.0f} ms", "cit_recall": pct(a["citation_recall"]),
         "cit_prec": pct(a["citation_precision"]), "f1": a["answer_f1"]}
    v["run_note"] = ("Numbers in this report come from a run against the hosted endpoint." if a["online"] else
                     "**Draft generated in offline-simulator mode.** Retrieval numbers are real. Agent and baseline numbers come from the "
                     "deterministic stand-in model. Configure `.env` for Qwen/Qwen3-8B, run `python -m eval.run_all`, and this report "
                     "regenerates with the real numbers. Delete this note before submitting.")
    ft = a["failure_taxonomy"]
    v.update(fail_retrieval=ft.get("retrieval_miss", 0), fail_reasoning=ft.get("reasoning_error", 0), fail_tool=ft.get("tool_call_error", 0),
             fail_halluc=ft.get("hallucination", 0), fail_total=sum(ft.values()))
    cats = {}
    for item in json.loads("[" + ",".join((ROOT / "eval" / "eval_set.jsonl").read_text(encoding="utf-8").split("\n")[:-1]) + "]"):
        cats.setdefault(item["category"], [0, item["expected_behavior"]])[0] += 1
    b = {"TABLE_EVALSET": table(["Category", "n", "Expected behaviour"], [[make_report.CAT.get(k, k), n, e] for k, (n, e) in cats.items()]),
         "TABLE_CATEGORY": table(["Category", "Correct", "Accuracy"], [[make_report.CAT.get(k, k), f"{c['correct']}/{c['n']}", pct(c["accuracy"])] for k, c in a["by_category"].items()]),
         "TABLE_FAILED": table(["ID", "Question", "Expected → got", "Failure"], [[i["id"], i["question"] if len(i["question"]) <= 60 else i["question"][:58].rstrip() + "…", f"{i['expected']} → {i['behavior']}", i["failure"].replace("_", " ")]
                                                                                  for i in [x for x in agent["items"] if not x["correct"]][:FAILED_ROWS]])}
    n_failed = sum(not x["correct"] for x in agent["items"])
    v["failed_note"] = f" (first {FAILED_ROWS} of {n_failed}; the full list is in evaluation_report.md)" if n_failed > FAILED_ROWS else ""
    if base:
        st = base["strategies"]
        b["TABLE_BASELINE"] = table(["Strategy", "Accuracy", "Answer F1", "Valid JSON", "Model calls", "Tokens/query"],
                                    [[make_report.STRAT[k], pct(s["accuracy"]), s["answer_f1"], pct(s["json_valid_rate"]), s["llm_calls_per_query"], f"{s['avg_tokens']:.0f}"] for k, s in st.items()]
                                    + [["**Agent (final system)**", f"**{pct(a['accuracy'])}**", a["answer_f1"], "–", a["avg_llm_calls"], f"{a['avg_tokens']:.0f}"]])
        modes = sorted({m for s in st.values() for m in s["breakdowns"]})
        b["TABLE_BREAKS"] = table(["Failure mode"] + [make_report.STRAT[k] for k in st], [[m.replace("_", " ")] + [s["breakdowns"].get(m, 0) for s in st.values()] for m in modes])
        best = max(st, key=lambda k: st[k]["accuracy"])
        v.update(base_zero_acc=pct(st["zero_shot"]["accuracy"]), base_best_acc=pct(st[best]["accuracy"]), base_best_name=make_report.STRAT[best])
    if ret:
        grid = [x for x in ret["grid"] if not x.get("skipped")]   # a cross-encoder row without its model is skipped, not reported
        g = {(x["chunking"], x["mode"]): x for x in grid}
        dep_key = (a.get("chunking", settings.chunking), a.get("retrieval_mode", settings.retrieval_mode))
        chunkings = [c for c in ("doc", "section", "section_bare", "window") if any(k[0] == c for k in g)]
        modes = [m for m in ("bm25", "dense", "hybrid", "hybrid_rerank", "hybrid_ce") if any(k[1] == m for k in g)]

        def cell(c, m):
            x = g.get((c, m))
            if not x:
                return "–"
            text = f"{x['r5']:.3f} / {x['mrr']:.3f}"
            return f"**{text}**" if (c, m) == dep_key else text
        b["TABLE_RETRIEVAL"] = table(["Chunking / mode", *modes], [[c, *(cell(c, m) for m in modes)] for c in chunkings])
        dep = g.get(dep_key, ret["best"])   # what the agent run actually used
        v.update(ret_n=ret["n_queries"], ret_embedder=ret["embedder"], ret_r5=f"{dep['r5']:.3f}",
                 ret_r5_section_bm25=f"{g[('section', 'bm25')]['r5']:.3f}", ret_r5_bare_bm25=f"{g[('section_bare', 'bm25')]['r5']:.3f}")
    if faults:
        f = faults["summary"]
        v.update(fault_rate=f"{f['fault_rate'] * 100:.0f}%", fault_acc=pct(f["accuracy"]), fault_repairs=f["json_repairs"],
                 fault_retries=f["json_retries"], fault_failures=f["json_failures"])
    else:
        v.update(fault_rate="30%", fault_acc="(run offline fault test)", fault_repairs="–", fault_retries="–", fault_failures="–")
    if rt:
        b["TABLE_REDTEAM"] = table(["Red-team suite", "Passed"], [[k.replace("_", " "), f"{s['passed']}/{s['n']}"] for k, s in rt["suites"].items()])
        v.update(rt_passed=sum(s["passed"] for s in rt["suites"].values()), rt_total=sum(s["n"] for s in rt["suites"].values()))
    inc = load("incidents")
    if inc:
        b["TABLE_INCIDENTS"] = make_report.incident_results(inc, compact=True)
        sh, ag = inc["rca"]["all"], inc["agent"]
        v.update(inc_top1=pct(sh["top1"]), inc_n=sh["n"], inc_tx=pct(inc["transactions"]["accuracy"]), inc_tx_n=inc["transactions"]["n"],
                 inc_agent=pct(ag["accuracy"]), inc_agent_n=ag["n"], inc_lag=f"{sh['detect_lag_min_median']:g}")
    portal = load("portal")
    if portal:
        b["TABLE_PORTAL"] = make_report.portal_results(portal)
        v.update(portal_n=portal["summary"]["n"], portal_acc=pct(portal["summary"]["accuracy"]),
                 portal_line="; ".join(f"{make_report.PORTAL_LABELS.get(k, k).lower()} {c['passed']}/{c['n']}" for k, c in portal["categories"].items())
                 + f" ({portal['summary']['passed']}/{portal['summary']['n']} overall)")
    for name in ("TABLE_CATEGORY", "TABLE_REDTEAM", "TABLE_INCIDENTS"):   # the report has 12 pages: long narrow tables go two-up
        if name in b:
            b[name] = side_by_side(b[name])
    return v, b


def knowledge_base():
    """Document counts for the report: customer guides in data/guides, internal documents in data/ops-kb."""
    customer = sum(1 for _ in (DATA / "guides").rglob("*.pdf"))
    internal = sum(1 for _ in (DATA / "ops-kb").rglob("*.pdf"))
    topics = sum(1 for d in (DATA / "guides").iterdir() if d.is_dir()) + sum(1 for d in (DATA / "ops-kb").iterdir() if d.is_dir())
    return {"kb_initial": KB_INITIAL, "kb_now": customer + internal, "kb_customer": customer, "kb_internal": internal, "kb_topics": topics}


def build_report(out_dir):
    """Technical report (title page, team table, contents, numbered sections) -> .md, .docx and .pdf.
    Built twice: the first PDF tells which page each heading landed on, the second prints those numbers in the contents."""
    v, b = values_and_blocks()
    v.update(knowledge_base())
    from datetime import date

    v["report_date"] = date.today().strftime("%d %B %Y").lstrip("0")   # the day the report is built for submission
    figures = DOCS / "figures"
    if figures.exists():
        shutil.copytree(figures, out_dir / "figures", dirs_exist_ok=True)
    template = (DOCS / "technical_report_template.md").read_text(encoding="utf-8")
    heads = headings(template)
    template = template.replace("{{PAGE_BREAK}}", PAGE_BREAK)
    template = re.sub(r"\{\{(TABLE_\w+)\}\}", lambda m: b.get(m.group(1), "_(not available: run eval.run_all)_"), template)
    template = re.sub(r"\{\{(?!TOC\}\})(\w+)\}\}", lambda m: str(v.get(m.group(1), "–")), template)
    md = out_dir / "technical_report.md"
    pages = [None] * len(heads)
    for _ in range(2):
        md.write_text(template.replace("{{TOC}}", contents(heads, pages)), encoding="utf-8")
        made = to_word_and_pdf(md, REPORT_REFERENCE)
        pdf = md.with_suffix(".pdf")
        if not pdf.exists():
            break
        pages = heading_pages(pdf, heads)
    if pdf.exists():
        try:
            from pypdf import PdfReader

            n = len(PdfReader(str(pdf)).pages)
            if n != REPORT_PAGES:
                print(f"  WARNING: technical_report.pdf has {n} pages, not {REPORT_PAGES}: shorten or lengthen docs/technical_report_template.md")
        except Exception:
            pass
    return ["technical_report.md", *made]


def export_traces(out_dir, limit=60):
    from helpdesk.tracing import setup_tracing

    store = setup_tracing(settings)
    traces = store.list_traces(limit)
    full = [{"summary": t, "spans": store.get_trace(t["trace_id"])} for t in traces]
    text = json.dumps(full, indent=1, default=str)
    # keep machine-specific absolute paths (project folder, virtualenv, Python install) out of the export
    root = str(Path(__file__).resolve().parent.parent)
    text = text.replace(root + "/", "").replace(root + "\\\\", "")
    text = re.sub(r'(File \\")[^"\\]*?((?:site-packages|lib/python3[.0-9]*)/)', r"\1<python>/\2", text)
    (out_dir / "traces_export.json").write_text(text, encoding="utf-8")
    rows = [[t["question"][:70].replace("|", "/"), t["intent"], t["outcome"], f"{t['duration_ms']:.0f} ms", t["spans"], t["tool_calls"], t["tokens"]] for t in traces]
    md = ["# Trace dashboard export", "", f"The {len(traces)} most recent real query executions, recorded as OpenTelemetry traces. Open the app's **Traces** page "
          "for the interactive waterfall view, or run `docker compose up` and open Jaeger at http://localhost:16686.", "",
          table(["Question (PII redacted)", "Intent", "Outcome", "Duration", "Spans", "Tool calls", "Tokens"], rows)]
    (out_dir / "traces_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main():
    make_report.main()
    w1, w2, w3, w4, fin, ext = (D / n for n in ("week-1", "week-2", "week-3", "week-4", "final", "extension-incident-rca"))
    for d in (w1, w2, w3, w4, fin, ext):
        d.mkdir(parents=True, exist_ok=True)
    # Week 1: task decomposition + prompt baseline (gate: eval set frozen, baseline recorded)
    copy(DOCS / "01_task_specification.md", w1 / "01_task_specification.md")
    copy(ROOT / "eval" / "eval_set.jsonl", w1 / "eval_set.jsonl")
    copy(DOCS / "02_prompt_baseline.md", w1 / "02_prompt_baseline.md")
    copy(RES / "baseline.json", w1 / "baseline_results.json")
    # Week 2: RAG
    copy(DOCS / "03_retrieval.md", w2 / "03_retrieval.md")
    copy(RES / "retrieval.json", w2 / "retrieval_results.json")
    # Week 3: agentic layer (+ first end-to-end numbers)
    copy(DOCS / "04_agent_design.md", w3 / "04_agent_design.md")
    copy(RES / "agent.json", w3 / "agent_results.json")
    copy(RES / "agent_faults.json", w3 / "fault_injection_results.json")
    # Week 4: evaluation + observability + ship it
    copy(DOCS / "05_evaluation_report.md", w4 / "05_evaluation_report.md")
    copy(DOCS / "06_responsible_ai.md", w4 / "06_responsible_ai.md")
    copy(RES / "redteam.json", w4 / "redteam_results.json")
    export_traces(w4)
    # Scope extension: transaction failures across Netbanking + Mobile Banking (incident RCA)
    copy(DOCS / "09_incident_rca.md", ext / "09_incident_rca.md")
    copy(ROOT / "eval" / "eval_set_incidents.jsonl", ext / "eval_set_incidents.jsonl")
    copy(RES / "incidents.json", ext / "incidents_results.json")
    portals = D / "extension-portals"
    portals.mkdir(parents=True, exist_ok=True)
    copy(DOCS / "10_portals_and_access.md", portals / "10_portals_and_access.md")
    copy(ROOT / "eval" / "eval_set_portal.jsonl", portals / "eval_set_portal.jsonl")
    copy(RES / "portal.json", portals / "portal_results.json")
    kb = ROOT / "data" / "ops-kb" / "kb_index.json"
    copy(kb, ext / "knowledge_documents_index.json")
    # Final deliverables
    copy(DOCS / "05_evaluation_report.md", fin / "evaluation_report.md")
    eval_docs = to_word_and_pdf(fin / "evaluation_report.md")
    copy(DOCS / "08_demo_script.md", fin / "demo_script.md")
    made = build_report(fin)
    from eval import audit_report, error_report, summary_report

    made += summary_report.build(fin) + error_report.build(fin) + audit_report.build(fin)
    print("deliverables/ refreshed:", ", ".join(made + eval_docs))


if __name__ == "__main__":
    main()
