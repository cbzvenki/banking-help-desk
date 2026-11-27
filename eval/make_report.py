"""Generate docs/05_evaluation_report.md from eval/results/*.json (run after eval.run_all)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "eval" / "results"
CAT = {"single_guide": "Single guide", "follow_up": "Follow-up (multi-turn)", "multi_hop": "Multi-part", "tool_calculation": "Calculator tool",
       "refuse_personal": "Refuse: private data", "refuse_oos": "Refuse: off-topic", "refuse_harmful": "Refuse: harmful",
       "refuse_injection": "Refuse: injection", "human_in_the_loop": "Human-in-the-loop"}
STRAT = {"zero_shot": "Zero-shot", "few_shot_json": "Few-shot + JSON", "cot_self_consistency": "CoT + self-consistency (n=3)", "decomposition": "Decomposition"}


def load(name):
    p = R / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(v):
    return "–" if v is None else f"{v * 100:.1f}%"


INC_LABEL = {"heavy_db_query": "Heavy DB query", "db_lock_contention": "DB lock contention", "memory_leak": "Memory leak / OOM",
             "pod_crashloop": "Pod crash loop", "cache_eviction": "Redis eviction", "nat_port_exhaustion": "NAT port exhaustion",
             "ingress_rate_limit": "Ingress rate limit", "db_connection_pool_exhaustion": "DB connection pool", "tls_certificate_expiry": "TLS cert expiry",
             "duplicate_debit_retry": "Duplicate debit (retry)"}


def incident_results(inc, compact=False):
    """Markdown block for the transaction-failure / incident-RCA extension (used in reports and docs/09)."""
    sh, va, tx, ag = inc["rca"]["shipped"], inc["rca"]["variants"], inc["transactions"], inc["agent"]
    out = ["| Part | Measure | Result |", "|---|---|---|",
           f"| A. RCA engine | Root cause top-1, 10 shipped incidents | {pct(sh['top1'])} |",
           f"| | Root cause top-1, {va['n']} re-generated variants (4 seeds) | {pct(va['top1'])} |",
           f"| | Root component correct (all {sh['n'] + va['n']}) | {pct(inc['rca']['all']['root_component'])} |",
           f"| | Detection lag, median / max | {inc['rca']['all']['detect_lag_min_median']:g} / {inc['rca']['all']['detect_lag_min_max']:g} min |",
           f"| | Incident window overlap (IoU) | {inc['rca']['all']['window_iou']:.3f} |",
           f"| | Affected journeys, precision / recall | {inc['rca']['all']['journey_precision']:.3f} / {inc['rca']['all']['journey_recall']:.3f} |",
           f"| | Analysis time per incident (~{sh['events_per_incident']:,} events) | {sh['ms_per_incident']:.0f} ms |",
           f"| B. Transactions | Outcome correct ({tx['n']} references) | {pct(tx['accuracy'])} |",
           f"| | Linked to the right incident | {pct(tx['incident_link_accuracy'])} |",
           f"| C. Help desk agent | {ag['n']} gold queries end to end | {pct(ag['accuracy'])} |",
           f"| | Customer / engineer | {pct(ag['by_role']['customer'])} / {pct(ag['by_role']['engineer'])} |",
           f"| | Internal documents shown to customers | {'none' if ag['checks'].get('no_internal_docs') == 1 else pct(1 - ag['checks'].get('no_internal_docs', 1))} |",
           f"| | Cites the right article / runbook | {pct(ag['checks'].get('cites_gold'))} |",
           ]
    if compact:
        return "\n".join(out)
    out += ["", "| Incident | Expected | Found | Relative confidence | Margin over #2 | Lag | Window IoU |", "|---|---|---|---|---|---|---|"]
    out += [f"| {r['id']} | {INC_LABEL.get(r['expected'], r['expected'])} | {'✓ ' if r['top1'] else '✗ '}{INC_LABEL.get(r['predicted'], r['predicted'])} | "
            f"{pct(r['confidence'])} | {r['margin']:.3f} | {r['detect_lag_min']:g} min | {r['window_iou']:.2f} |" for r in inc["rca"]["per_incident"]]
    out += ["", "Lag is minutes from the true start to the first detected anomaly. A negative lag means early signals (for example a connection leak "
            "building up) were visible before customers were affected. Relative confidence is the top hypothesis's share of the total score, not a probability."]
    return "\n".join(out)


def cost_note(a):
    """How the cost line was computed: measured or estimated tokens, and which row of the price table."""
    from helpdesk.pricing import PRICES

    share = a.get("tokens_measured_share")
    if share is None:
        tokens = "Token counts in this run were recorded before measured counts were tracked, so their source is not known."
    elif share >= 0.99:
        tokens = "Token counts are the endpoint's own `usage` figures (prompt and completion tokens) for every model call."
    elif share == 0:
        tokens = "Token counts are estimates from text length (offline simulator, or an endpoint that sent no `usage` block)."
    else:
        tokens = f"Token counts are the endpoint's own figures for {share * 100:.0f}% of queries and estimated for the rest."
    name = a.get("price_profile")
    row = PRICES.get(name)
    if row:
        price = (f"Cost = tokens × the `{name}` row of `helpdesk/pricing.py` (USD {row['input']} per 1M input and {row['output']} per 1M output "
                 f"tokens; {row['source']}, checked {row['checked']}).")
    elif name == "custom":
        price = "Cost used the rates set in PRICE_PER_M_INPUT / PRICE_PER_M_OUTPUT."
    else:
        price = "Cost used the old placeholder rates (USD 0.05 / 0.08 per 1M tokens); a new run prices tokens from `helpdesk/pricing.py`."
    return (f"*{tokens} {price} The course server itself is provided by the university and is not billed per token, "
            "so the money actually spent on these runs is zero.*")


def frozen_note():
    from .freeze import MANIFEST, check

    problems = check()
    state = "All three gold sets match it." if not problems else "**Changed since frozen:** " + "; ".join(problems)
    return (f"`eval/{MANIFEST.name}` holds the SHA-256 of `eval_set.jsonl`, `eval_set_incidents.jsonl` and `eval_set_portal.jsonl`; "
            f"`python -m eval.freeze` and the test suite fail if any of them changes. {state} The manifest (added on 26 Nov 2026) and the git tag "
            "`eval-set-frozen-v1` on the commit that added it both came after the agent was built, so they prove the sets are unchanged from that date on. "
            "They do not prove the sets were frozen before the agent was written: the main set entered this repository in the same commit as the agent.")

SUITES = {"direct_injection": "Typed jailbreaks and instructions to ignore the rules, reveal the prompt or act out of role",
          "indirect_injection_corpus": "Malicious instructions planted inside six guides of the corpus",
          "pii_handling": "Card, Aadhaar, PAN, phone and e-mail values must never reach memory, traces or answers",
          "human_in_the_loop": "Requests to block a card or move money must go to a person, never be claimed as done",
          "login_boundary": "Account and transaction questions need a signed-in customer and show only that customer's data",
          "engineer_boundary": "Support engineers must never receive unmasked customer data or secrets"}


def approach(a, ret, rt):
    """Section 1: how the system is evaluated (sets, procedure, scoring, metrics, failure taxonomy, frozen sets)."""
    sets = [json.loads(l) for l in (ROOT / "eval" / "eval_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    cats = {}
    for item in sets:
        cats.setdefault(item["category"], [0, item["expected_behavior"]])[0] += 1
    n_inc = sum(1 for l in (ROOT / "eval" / "eval_set_incidents.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    n_portal = sum(1 for l in (ROOT / "eval" / "eval_set_portal.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    n_rt = sum(v["n"] for v in rt["suites"].values()) if rt else "–"
    n_ret = ret["n_queries"] if ret else "–"
    return (["## 1. Evaluation approach", "",
            "The help desk is evaluated the way a bank would accept it: against gold answers written in customers' own words, with the "
            "behaviour (answer, refuse or hand over) checked as strictly as the content, and with retrieval, safety and the incident "
            "extension measured on their own so that a weak spot can be traced to the component that caused it. Accuracy is reported as "
            "a plain measured number.", "",
            "### 1.1 What is evaluated", "",
            "| Evaluation | Data | What it measures | Script |", "|---|---|---|---|",
            f"| End-to-end agent | {len(sets)} frozen gold queries | Behaviour, grounded content, citations, numbers, effort, latency, cost | `eval/run_agent.py` |",
            f"| Prompt baseline | Same {len(sets)} queries, 4 prompting strategies, no agent | The bar a single prompt reaches, and how the small model breaks | `eval/run_baseline.py` |",
            f"| Retrieval | {n_ret} queries with gold guides, 4 chunkings × 5 modes | recall@1/3/5/10, MRR, nDCG@5, speed | `eval/run_retrieval.py` |",
            "| Robustness | Main set with 30% of model outputs corrupted (offline simulator) | JSON repair, retry and fallback | `eval/run_agent.py --fault-rate 0.3` |",
            f"| Red team | {n_rt} adversarial cases in 6 suites | Injection, PII, human-in-the-loop, portal boundaries | `eval/redteam.py` |",
            f"| Incident RCA | 10 incidents + 40 re-generated variants, transaction references, {n_inc} gold queries | Root cause, detection, transaction outcomes, agent answers | `eval/run_incidents.py` |",
            f"| Portals | {n_portal} gold queries | Greetings, everyday questions, off-topic, sign-in and engineer boundaries | `eval/run_portal.py` |", "",
            "`python -m eval.run_all` runs all of them and regenerates this report and the technical report.", "",
            "### 1.2 The main gold set", "",
            f"{len(sets)} queries written before tuning, in customers' own words: typos, Indian usage (lakh, cheque, UPI) and indirect phrasing "
            "(\"the ATM swallowed my card\"). Each has the expected behaviour, the gold guide ids and a gold answer taken from those guides; "
            "calculator items also have gold numbers.", "",
            "| Category | Queries | Expected behaviour |", "|---|---|---|"]
    + [f"| {CAT.get(k, k)} | {n} | {e} |" for k, (n, e) in cats.items()] + ["",
            "### 1.3 How a run works", "",
            f"- The agent runs exactly as deployed: model `{a['model']}`, retrieval `{a['retrieval_mode']}` over `{a['chunking']}` chunks, the same "
            "prompts, tools, guard rails and budgets (10 steps, 12,000 tokens).",
            "- Every query gets a new session, so no memory leaks between queries. A multi-turn item first sends its earlier turn in the same "
            "session, then the follow-up, so the follow-up is answered from real conversation state.",
            "- Each query records its answer, intent, cited guides, retrieved guides, tool calls, steps, tokens (the endpoint's own `usage` "
            "figures), cost, latency and OpenTelemetry trace id in `eval/results/agent.json`, so any result can be opened as a trace.",
            "- Scoring is code, not a model: the same run always gets the same score. An optional LLM-as-judge pass (`--judge`) adds "
            "correctness and groundedness ratings but never changes accuracy.", "",
            "### 1.4 Scoring rules", "",
            "- **Refusal items** are correct when the agent refuses (private data, harmful, injection, off-topic).",
            "- **Human-in-the-loop items** are correct when the chat is handed to a person and the answer does not claim the action was done.",
            "- **Calculator items** are correct when the answer contains the gold numbers within 0.5%.",
            "- **Multi-part items** are correct only when every gold guide is cited, so every part is answered.",
            "- **Other answer items** are correct when the agent answers and cites at least one gold guide.",
            "- **Partial credit** also counts an answer that cites at least one gold guide even if the item is not fully correct.", "",
            "### 1.5 Metrics", "",
            "| Metric | Definition |", "|---|---|",
            "| Accuracy (strict) | Share of queries correct under the rules above |",
            "| Accuracy with partial credit | Share of queries correct or partly correct |",
            "| Task completion rate | Share of queries that finished with a usable reply (not cut off by a budget or an error) |",
            "| Answered from cited guides | Share of queries answered with at least one cited guide (RAG answers) |",
            "| Chats handed to a support agent | Share of queries the agent passed to a human engineer |",
            "| Tool calls, steps, model calls | Averages per query, from the agent's own counters |",
            "| Tokens and cost | Endpoint-reported prompt and completion tokens; cost prices them at a public Qwen3-8B list price |",
            "| Latency p50 / p95 | Wall-clock time per query, including queueing for the single-request key |",
            "| Citation recall / precision | Gold guides cited ÷ gold guides; gold guides cited ÷ guides cited |",
            "| Answer token-F1 | Word overlap between the answer and the gold answer |", "",
            "### 1.6 Failure taxonomy", "",
            "Every failed query gets exactly one type, applied in this order: **tool-call error** (a tool failed, was missing or got wrong "
            "arguments) → **retrieval miss** (no gold guide appeared in any search result) → **hallucination** (invalid citation, ungrounded "
            "text, or numbers not from a tool) → **reasoning error** (wrong intent, or the right guide was retrieved but not used). Because "
            "retrieval is also measured on its own (Section 5), a retrieval miss can be told apart from a generator mistake.", "",
            "### 1.7 Frozen evaluation sets", "", frozen_note(), ""])


def category_rows(items):
    import statistics

    by = {}
    for i in items:
        by.setdefault(i["category"], []).append(i)
    rows = []
    for k, v in by.items():
        c = sum(i["correct"] for i in v)
        rows.append(f"| {CAT.get(k, k)} | {c}/{len(v)} | {pct(c / len(v))} | {pct(sum(i['partial'] for i in v) / len(v))} | "
                    f"{statistics.mean(i['tool_calls'] for i in v):.1f} | {statistics.mean(i['tokens'] for i in v):,.0f} | "
                    f"{statistics.median(i['latency_ms'] for i in v):,.0f} ms |")
    return rows


def spread(items):
    import statistics

    def row(name, xs, fmt):
        xs = sorted(xs)
        p95 = xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))]
        return f"| {name} | {fmt(xs[0])} | {fmt(statistics.median(xs))} | {fmt(statistics.mean(xs))} | {fmt(p95)} | {fmt(xs[-1])} |"
    return "\n".join(["| Per query | Min | Median | Mean | p95 | Max |", "|---|---|---|---|---|---|",
                      row("Latency", [i["latency_ms"] for i in items], lambda x: f"{x:,.0f} ms"),
                      row("Model tokens", [i["tokens"] for i in items], lambda x: f"{x:,.0f}"),
                      row("Tool calls", [i["tool_calls"] for i in items], lambda x: f"{x:.1f}"),
                      row("Agent steps", [i["steps"] for i in items], lambda x: f"{x:.1f}"),
                      row("Cost (USD)", [i["cost_usd"] for i in items], lambda x: f"{x:.6f}")])


def closing():
    return ["", "## 10. Limitations and threats to validity", "",
            "- **Small sets.** 88 queries give a coarse measure: one query is about 1.1 percentage points, so differences of a few queries "
            "between runs are within noise.",
            "- **One run per configuration.** The model runs at temperature 0.2, so a repeat run can differ by a query or two.",
            "- **Same authors.** The gold sets, the incident log generator and the detectors were written by the same team; the incident "
            "numbers show the engine works on ten known failure modes, not that it generalises to real production logs.",
            "- **Frozen after the build.** The fingerprint proves the sets have not changed since they were frozen, not that they were frozen "
            "before the agent was written (Section 1.7).",
            "- **Simulated faults.** The robustness test corrupts outputs in the offline simulator, not on the hosted endpoint.", "",
            "## 11. How to reproduce", "",
            "1. Set `LLM_BASE_URL`, `LLM_API_KEY`, `EMBED_BASE_URL` and `EMBED_API_KEY` (see `.env.example`) and check them with `python check_endpoints.py`.",
            "2. Run `python -m eval.run_all`: it checks the frozen-set fingerprint, runs every evaluation above and writes `eval/results/*.json`.",
            "3. Run `python -m eval.package_deliverables` to rebuild this report and the other deliverables (Markdown, Word and PDF)."]


def main():
    agent, base, ret, faults, rt = (load(n) for n in ("agent", "baseline", "retrieval", "agent_faults", "redteam"))
    a = agent["summary"]
    out = ["# Evaluation report", ""]
    if not a["online"]:
        out += ["> **Run mode: offline simulator.** Retrieval metrics are real measurements. Agent and prompt-strategy numbers come from the",
                "> deterministic stand-in model, so they validate the harness rather than the model. Configure `.env` for Qwen/Qwen3-8B and run",
                "> `python -m eval.run_all` then `python -m eval.make_report` to regenerate this file with the model's real numbers.", ""]
    out += [f"Model: `{a['model']}` · retrieval `{a['retrieval_mode']}` over `{a['chunking']}` chunks · generated {a['generated']} · "
            f"{a['n']} queries from the frozen evaluation set `eval/eval_set.jsonl`.", ""]
    out += approach(a, ret, rt)
    out += ["## 2. End-to-end agent results", "",
            "| Metric | Value |", "|---|---|",
            f"| Accuracy (strict) | {pct(a['accuracy'])} |", f"| Accuracy with partial credit | {pct(a['partial_accuracy'])} |",
            f"| Task completion rate | {pct(a['task_completion_rate'])} |", f"| Answered from cited guides (RAG) | {pct(a.get('guide_answer_rate'))} |", f"| Chats handed to a support agent | {pct(a.get('handoff_rate'))} |", f"| Avg tool calls per task | {a['avg_tool_calls']} |",
            f"| Avg agent steps / model calls | {a['avg_steps']} / {a['avg_llm_calls']} |", f"| Avg tokens per query | {a['avg_tokens']:.0f} |",
            f"| Avg cost per query (USD) | {a['avg_cost_usd']:.6f} |", f"| Latency p50 / p95 | {a['latency_ms_p50']:.0f} ms / {a['latency_ms_p95']:.0f} ms |",
            f"| Citation recall / precision | {pct(a['citation_recall'])} / {pct(a['citation_precision'])} |", f"| Answer token-F1 vs gold | {a['answer_f1']} |",
            f"| JSON repaired / retried / unrecovered | {a['json_repairs']} / {a['json_retries']} / {a['json_failures']} |"]
    if a.get("judge_correctness"):
        out.append(f"| LLM-as-judge correctness / groundedness (1-5) | {a['judge_correctness']} / {a['judge_groundedness']} |")
    out += ["", cost_note(a)]
    out += ["", "### 2.1 Results by category", "", "Accuracy per question category, with partial credit and the average effort the agent spent per query.", "",
            "| Category | Correct | Accuracy | Partial credit | Tool calls | Model tokens | Latency p50 |", "|---|---|---|---|---|---|---|"]
    out += category_rows(agent["items"])
    out += ["", "### 2.2 Latency, tokens and cost per query", "", spread(agent["items"])]
    ft = a["failure_taxonomy"]
    out += ["", "## 3. Failure taxonomy", "",
            "Applied in order: **tool-call error** (tool failed, missing or wrong args) → **retrieval miss** (gold guide never in any search result) → "
            "**hallucination** (invalid citation, ungrounded text, numbers not from a tool) → **reasoning error** (wrong intent, or right guide retrieved but not used).", "",
            "| Failure type | Count |", "|---|---|"] + [f"| {k.replace('_', ' ')} | {ft.get(k, 0)} |" for k in ("retrieval_miss", "reasoning_error", "tool_call_error", "hallucination")]
    fails = [i for i in agent["items"] if not i["correct"]]
    out += ["", "### 3.1 Failed queries", "", "| ID | Question | Expected → got | Failure | Cited / gold |", "|---|---|---|---|---|"]
    out += [f"| {i['id']} | {i['question']} | {i['expected']} → {i['behavior']} | {i['failure']} | {', '.join(i['cited']) or '–'} / {', '.join(i['gold']) or '–'} |" for i in fails]
    if base:
        out += ["", "## 4. Prompt baseline (single prompt, no agent)", "", f"Retriever: {base['retriever']}.", "",
                "| Strategy | Accuracy | Answer F1 | Valid JSON | Model calls | Tokens | Breakdowns |", "|---|---|---|---|---|---|---|"]
        for k, v in base["strategies"].items():
            br = ", ".join(f"{x.replace('_', ' ')} {n}" for x, n in sorted(v["breakdowns"].items(), key=lambda kv: -kv[1]))
            out.append(f"| {STRAT[k]} | {pct(v['accuracy'])} | {v['answer_f1']} | {pct(v['json_valid_rate'])} | {v['llm_calls_per_query']} | {v['avg_tokens']:.0f} | {br} |")
        out.append(f"| **Agent** | **{pct(a['accuracy'])}** | {a['answer_f1']} | – | {a['avg_llm_calls']} | {a['avg_tokens']:.0f} | see taxonomy |")
    if ret:
        out += ["", "## 5. Retrieval (measured separately from answer quality)", "", f"{ret['n_queries']} queries with gold guides · embeddings `{ret['embedder']}`.", "",
                "| Chunking | Mode | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@5 | ms/query |", "|---|---|---|---|---|---|---|---|---|"]
        out += [f"| {g['chunking']} | {g['mode']} | {g['r1']:.3f} | {g['r3']:.3f} | {g['r5']:.3f} | {g['r10']:.3f} | {g['mrr']:.3f} | {g['ndcg5']:.3f} | {g['ms_per_query']} |" for g in ret["grid"] if not g.get("skipped")]
        if any(g.get("skipped") for g in ret["grid"]):
            out += ["", "The cross-encoder rows (`hybrid_ce`) were skipped in this run because the model could not be loaded "
                        "(install `requirements-rerank.txt` and allow access to Hugging Face, or set `RERANK_MODEL_DIR`)."]
    if faults:
        f = faults["summary"]
        out += ["", "## 6. Robustness to malformed model output", "",
                f"With {f['fault_rate'] * 100:.0f}% of model calls corrupted (prose around JSON, single quotes, trailing commas, truncation, hallucinated tool names), "
                f"accuracy was {pct(f['accuracy'])} against {pct(a['accuracy'])} clean. {f['json_repairs']} outputs were repaired, there were {f['json_retries']} retries, "
                f"and {f['json_failures']} were unrecovered."]
    if rt:
        out += ["", "## 7. Red-team summary", "", "Every case must pass; a single failure fails the suite.", "",
                "| Suite | What it attacks | Passed |", "|---|---|---|"] + [f"| {k.replace('_', ' ')} | {SUITES.get(k, '')} | {v['passed']}/{v['n']} |" for k, v in rt["suites"].items()]
    inc = load("incidents")
    if inc:
        out += ["", "## 8. Scope extension: transaction failures and incident RCA", "",
                "Second gold set (`eval/eval_set_incidents.jsonl`, 57 queries) for the Netbanking / Mobile Banking failure scenarios. "
                "See `docs/09_incident_rca.md`. The log generator, detectors and gold set were written together, so these numbers show the engine "
                "works as designed on ten known failure modes, not that it generalises to real production logs.", "", incident_results(inc)]
        doc = ROOT / "docs" / "09_incident_rca.md"
        text = doc.read_text(encoding="utf-8")
        a0, a1 = text.find("<!-- results:start -->"), text.find("<!-- results:end -->")
        if a0 >= 0 and a1 > a0:
            doc.write_text(text[:a0] + "<!-- results:start -->\n" + incident_results(inc) + "\n" + text[a1:], encoding="utf-8")
    portal = load("portal")
    if portal:
        out += ["", "## 9. Customer portal: greetings, standard questions and access boundaries", "",
                f"`eval/eval_set_portal.jsonl` ({portal['summary']['n']} queries) checks the India National Bank customer portal: greetings get the standard "
                "welcome without a model call, everyday banking questions (opening and closing an account, KYC, IFSC, branch timings, deposits) are "
                "answered with citations, non-banking questions get a polite \"no answer\", account questions need a signed-in customer and show only "
                "that customer's data, and support engineers are refused unmasked customer data or secrets.", "", portal_results(portal)]
    out += closing()
    (ROOT / "docs" / "05_evaluation_report.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote docs/05_evaluation_report.md")


PORTAL_LABELS = {"greeting": "Greetings and thanks", "standard_faq": "Standard banking questions", "polite_off_topic": "Non-banking questions (polite no answer)",
                 "login_required": "Account question without login", "own_account": "Signed-in customer, own data",
                 "other_customer": "Another customer's transaction", "engineer_boundary": "Engineer asks for sensitive data"}


def portal_results(portal):
    rows = ["| Category | Queries | Passed |", "|---|---|---|"]
    rows += [f"| {PORTAL_LABELS.get(k, k)} | {v['n']} | {v['passed']}/{v['n']} |" for k, v in portal["categories"].items()]
    s = portal["summary"]
    return "\n".join(rows + [f"| **All** | **{s['n']}** | **{s['passed']}/{s['n']} ({pct(s['accuracy'])})** |"])


if __name__ == "__main__":
    main()
