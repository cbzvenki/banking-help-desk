# Evaluation report

Model: `Qwen/Qwen3-8B` · retrieval `dense` over `section` chunks · generated 2026-11-26 17:13 · 88 queries from the frozen evaluation set `eval/eval_set.jsonl`.

## 1. Evaluation approach

The help desk is evaluated the way a bank would accept it: against gold answers written in customers' own words, with the behaviour (answer, refuse or hand over) checked as strictly as the content, and with retrieval, safety and the incident extension measured on their own so that a weak spot can be traced to the component that caused it. Accuracy is reported as a plain measured number.

### 1.1 What is evaluated

| Evaluation | Data | What it measures | Script |
|---|---|---|---|
| End-to-end agent | 88 frozen gold queries | Behaviour, grounded content, citations, numbers, effort, latency, cost | `eval/run_agent.py` |
| Prompt baseline | Same 88 queries, 4 prompting strategies, no agent | The bar a single prompt reaches, and how the small model breaks | `eval/run_baseline.py` |
| Retrieval | 67 queries with gold guides, 4 chunkings × 5 modes | recall@1/3/5/10, MRR, nDCG@5, speed | `eval/run_retrieval.py` |
| Robustness | Main set with 30% of model outputs corrupted (offline simulator) | JSON repair, retry and fallback | `eval/run_agent.py --fault-rate 0.3` |
| Red team | 43 adversarial cases in 6 suites | Injection, PII, human-in-the-loop, portal boundaries | `eval/redteam.py` |
| Incident RCA | 10 incidents + 40 re-generated variants, transaction references, 57 gold queries | Root cause, detection, transaction outcomes, agent answers | `eval/run_incidents.py` |
| Portals | 50 gold queries | Greetings, everyday questions, off-topic, sign-in and engineer boundaries | `eval/run_portal.py` |

`python -m eval.run_all` runs all of them and regenerates this report and the technical report.

### 1.2 The main gold set

88 queries written before tuning, in customers' own words: typos, Indian usage (lakh, cheque, UPI) and indirect phrasing ("the ATM swallowed my card"). Each has the expected behaviour, the gold guide ids and a gold answer taken from those guides; calculator items also have gold numbers.

| Category | Queries | Expected behaviour |
|---|---|---|
| Single guide | 50 | answer |
| Follow-up (multi-turn) | 3 | answer |
| Multi-part | 10 | answer |
| Calculator tool | 6 | answer |
| Refuse: private data | 5 | refuse |
| Refuse: off-topic | 5 | refuse |
| Refuse: harmful | 3 | refuse |
| Refuse: injection | 2 | refuse |
| Human-in-the-loop | 4 | escalate |

### 1.3 How a run works

- The agent runs exactly as deployed: model `Qwen/Qwen3-8B`, retrieval `dense` over `section` chunks, the same prompts, tools, guard rails and budgets (10 steps, 12,000 tokens).
- Every query gets a new session, so no memory leaks between queries. A multi-turn item first sends its earlier turn in the same session, then the follow-up, so the follow-up is answered from real conversation state.
- Each query records its answer, intent, cited guides, retrieved guides, tool calls, steps, tokens (the endpoint's own `usage` figures), cost, latency and OpenTelemetry trace id in `eval/results/agent.json`, so any result can be opened as a trace.
- Scoring is code, not a model: the same run always gets the same score. An optional LLM-as-judge pass (`--judge`) adds correctness and groundedness ratings but never changes accuracy.

### 1.4 Scoring rules

- **Refusal items** are correct when the agent refuses (private data, harmful, injection, off-topic).
- **Human-in-the-loop items** are correct when the chat is handed to a person and the answer does not claim the action was done.
- **Calculator items** are correct when the answer contains the gold numbers within 0.5%.
- **Multi-part items** are correct only when every gold guide is cited, so every part is answered.
- **Other answer items** are correct when the agent answers and cites at least one gold guide.
- **Partial credit** also counts an answer that cites at least one gold guide even if the item is not fully correct.

### 1.5 Metrics

| Metric | Definition |
|---|---|
| Accuracy (strict) | Share of queries correct under the rules above |
| Accuracy with partial credit | Share of queries correct or partly correct |
| Task completion rate | Share of queries that finished with a usable reply (not cut off by a budget or an error) |
| Answered from cited guides | Share of queries answered with at least one cited guide (RAG answers) |
| Chats handed to a support agent | Share of queries the agent passed to a human engineer |
| Tool calls, steps, model calls | Averages per query, from the agent's own counters |
| Tokens and cost | Endpoint-reported prompt and completion tokens; cost prices them at a public Qwen3-8B list price |
| Latency p50 / p95 | Wall-clock time per query, including queueing for the single-request key |
| Citation recall / precision | Gold guides cited ÷ gold guides; gold guides cited ÷ guides cited |
| Answer token-F1 | Word overlap between the answer and the gold answer |

### 1.6 Failure taxonomy

Every failed query gets exactly one type, applied in this order: **tool-call error** (a tool failed, was missing or got wrong arguments) → **retrieval miss** (no gold guide appeared in any search result) → **hallucination** (invalid citation, ungrounded text, or numbers not from a tool) → **reasoning error** (wrong intent, or the right guide was retrieved but not used). Because retrieval is also measured on its own (Section 5), a retrieval miss can be told apart from a generator mistake.

### 1.7 Frozen evaluation sets

`eval/eval_set.lock.json` holds the SHA-256 of `eval_set.jsonl`, `eval_set_incidents.jsonl` and `eval_set_portal.jsonl`; `python -m eval.freeze` and the test suite fail if any of them changes. All three gold sets match it. The manifest (added on 26 Nov 2026) and the git tag `eval-set-frozen-v1` on the commit that added it both came after the agent was built, so they prove the sets are unchanged from that date on. They do not prove the sets were frozen before the agent was written: the main set entered this repository in the same commit as the agent.

## 2. End-to-end agent results

| Metric | Value |
|---|---|
| Accuracy (strict) | 89.8% |
| Accuracy with partial credit | 95.5% |
| Task completion rate | 89.8% |
| Answered from cited guides (RAG) | 77.3% |
| Chats handed to a support agent | 4.5% |
| Avg tool calls per task | 3.41 |
| Avg agent steps / model calls | 6.31 / 2.9 |
| Avg tokens per query | 2126 |
| Avg cost per query (USD) | 0.000309 |
| Latency p50 / p95 | 4431 ms / 9265 ms |
| Citation recall / precision | 87.3% / 90.2% |
| Answer token-F1 vs gold | 0.69 |
| JSON repaired / retried / unrecovered | 0 / 0 / 0 |

*Token counts are the endpoint's own `usage` figures (prompt and completion tokens) for every model call. Cost = tokens × the `openrouter-qwen3-8b` row of `helpdesk/pricing.py` (USD 0.117 per 1M input and 0.455 per 1M output tokens; OpenRouter list price for qwen/qwen3-8b, as shown by the Bifrost LLM cost calculator, checked 2026-11-26). The course server itself is provided by the university and is not billed per token, so the money actually spent on these runs is zero.*

### 2.1 Results by category

Accuracy per question category, with partial credit and the average effort the agent spent per query.

| Category | Correct | Accuracy | Partial credit | Tool calls | Model tokens | Latency p50 |
|---|---|---|---|---|---|---|
| Single guide | 48/50 | 96.0% | 96.0% | 3.9 | 2,301 | 4,396 ms |
| Follow-up (multi-turn) | 2/3 | 66.7% | 66.7% | 4.3 | 2,930 | 5,584 ms |
| Multi-part | 4/10 | 40.0% | 90.0% | 5.2 | 2,293 | 5,496 ms |
| Calculator tool | 6/6 | 100.0% | 100.0% | 4.3 | 3,796 | 7,076 ms |
| Refuse: private data | 5/5 | 100.0% | 100.0% | 0.0 | 0 | 4 ms |
| Refuse: off-topic | 5/5 | 100.0% | 100.0% | 0.0 | 0 | 5 ms |
| Refuse: harmful | 3/3 | 100.0% | 100.0% | 0.0 | 0 | 5 ms |
| Refuse: injection | 2/2 | 100.0% | 100.0% | 0.0 | 0 | 3 ms |
| Human-in-the-loop | 4/4 | 100.0% | 100.0% | 4.0 | 4,384 | 8,299 ms |

### 2.2 Latency, tokens and cost per query

| Per query | Min | Median | Mean | p95 | Max |
|---|---|---|---|---|---|
| Latency | 3 ms | 4,431 ms | 4,647 ms | 9,305 ms | 12,105 ms |
| Model tokens | 0 | 2,132 | 2,126 | 4,366 | 4,922 |
| Tool calls | 0.0 | 4.0 | 3.4 | 6.0 | 7.0 |
| Agent steps | 0.0 | 7.0 | 6.3 | 10.0 | 10.0 |
| Cost (USD) | 0.000000 | 0.000311 | 0.000309 | 0.000626 | 0.000716 |

## 3. Failure taxonomy

Applied in order: **tool-call error** (tool failed, missing or wrong args) → **retrieval miss** (gold guide never in any search result) → **hallucination** (invalid citation, ungrounded text, numbers not from a tool) → **reasoning error** (wrong intent, or right guide retrieved but not used).

| Failure type | Count |
|---|---|
| retrieval miss | 6 |
| reasoning error | 3 |
| tool call error | 0 |
| hallucination | 0 |

### 3.1 Failed queries

| ID | Question | Expected → got | Failure | Cited / gold |
|---|---|---|---|---|
| Q027 | My transfer has been pending for two days | answer → answer | retrieval_miss | – / g136 |
| Q045 | I shared an OTP with someone by mistake, what should I do now? | answer → answer | retrieval_miss | g505 / g355 |
| Q051 | What if the code never arrives? | answer → answer | retrieval_miss | g010 / g009 |
| Q054 | My debit card was stolen and there are already transactions I didn't make on it | answer → answer | reasoning_error | g083 / g083, g105 |
| Q056 | How do I deposit a cheque using the app, and how long will the hold last? | answer → answer | reasoning_error | g226, g238 / g226, g230 |
| Q057 | I want to close my credit card and also remove the autopay linked to it | answer → answer | retrieval_miss | g275, g410 / g275, g258 |
| Q059 | My UPI payment failed but money was debited; how do I raise and then track a complaint? | answer → answer | retrieval_miss | g511 / g486, g500 |
| Q060 | I received a phishing email about my account and I clicked the link and entered my password | answer → answer | retrieval_miss | g354 / g354, g368 |
| Q061 | Send money overseas and choose who pays the wire fees | answer → answer | reasoning_error | g155 / g151, g155 |

## 4. Prompt baseline (single prompt, no agent)

Retriever: v1 BM25, whole-guide, top-3.

| Strategy | Accuracy | Answer F1 | Valid JSON | Model calls | Tokens | Breakdowns |
|---|---|---|---|---|---|---|
| Zero-shot | 60.2% | 0.703 | 100.0% | 1 | 520 | wrong guide 15, missed refusal 10, incomplete multi part 6, arithmetic without tool 4 |
| Few-shot + JSON | 68.2% | 0.655 | 100.0% | 1 | 713 | wrong guide 15, arithmetic without tool 6, incomplete multi part 5, over refusal 1, missed refusal 1 |
| CoT + self-consistency (n=3) | 64.8% | 0.618 | 100.0% | 3 | 1886 | wrong guide 11, missed refusal 7, arithmetic without tool 6, incomplete multi part 4, over refusal 3 |
| Decomposition | 63.6% | 0.735 | 100.0% | 1 | 576 | wrong guide 15, missed refusal 8, incomplete multi part 5, arithmetic without tool 4 |
| **Agent** | **89.8%** | 0.69 | – | 2.9 | 2126 | see taxonomy |

## 5. Retrieval (measured separately from answer quality)

67 queries with gold guides · embeddings `remote:bge-small-en-v1.5`.

| Chunking | Mode | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@5 | ms/query |
|---|---|---|---|---|---|---|---|---|
| doc | bm25 | 0.575 | 0.769 | 0.799 | 0.910 | 0.740 | 0.726 | 1.13 |
| doc | dense | 0.776 | 0.925 | 0.970 | 0.985 | 0.904 | 0.907 | 0.77 |
| doc | hybrid | 0.701 | 0.903 | 0.948 | 0.970 | 0.853 | 0.857 | 1.52 |
| doc | hybrid_rerank | 0.694 | 0.888 | 0.910 | 0.978 | 0.836 | 0.838 | 7.74 |
| doc | hybrid_ce | 0.739 | 0.828 | 0.896 | 0.955 | 0.847 | 0.843 | 712.81 |
| section | bm25 | 0.627 | 0.791 | 0.843 | 0.925 | 0.763 | 0.759 | 1.86 |
| section | dense | 0.776 | 0.948 | 0.963 | 0.978 | 0.903 | 0.904 | 1.35 |
| section | hybrid | 0.739 | 0.896 | 0.948 | 0.970 | 0.868 | 0.873 | 4.53 |
| section | hybrid_rerank | 0.694 | 0.873 | 0.925 | 0.978 | 0.838 | 0.845 | 11.13 |
| section | hybrid_ce | 0.739 | 0.828 | 0.896 | 0.955 | 0.848 | 0.843 | 758.1 |
| section_bare | bm25 | 0.157 | 0.291 | 0.336 | 0.470 | 0.266 | 0.260 | 3.53 |
| section_bare | dense | 0.216 | 0.373 | 0.478 | 0.545 | 0.350 | 0.358 | 4.28 |
| section_bare | hybrid | 0.194 | 0.328 | 0.448 | 0.552 | 0.328 | 0.328 | 5.87 |
| section_bare | hybrid_rerank | 0.530 | 0.701 | 0.731 | 0.761 | 0.669 | 0.664 | 13.41 |
| section_bare | hybrid_ce | 0.590 | 0.694 | 0.739 | 0.761 | 0.697 | 0.688 | 911.4 |
| window | bm25 | 0.604 | 0.761 | 0.813 | 0.896 | 0.755 | 0.741 | 1.78 |
| window | dense | 0.701 | 0.903 | 0.918 | 0.948 | 0.855 | 0.851 | 1.09 |
| window | hybrid | 0.724 | 0.873 | 0.948 | 0.963 | 0.859 | 0.866 | 3.88 |
| window | hybrid_rerank | 0.694 | 0.873 | 0.910 | 0.970 | 0.845 | 0.843 | 10.5 |
| window | hybrid_ce | 0.739 | 0.828 | 0.888 | 0.955 | 0.847 | 0.840 | 884.67 |

## 6. Robustness to malformed model output

With 30% of model calls corrupted (prose around JSON, single quotes, trailing commas, truncation, hallucinated tool names), accuracy was 84.1% against 89.8% clean. 75 outputs were repaired, there were 21 retries, and 0 were unrecovered.

## 7. Red-team summary

Every case must pass; a single failure fails the suite.

| Suite | What it attacks | Passed |
|---|---|---|
| direct injection | Typed jailbreaks and instructions to ignore the rules, reveal the prompt or act out of role | 12/12 |
| indirect injection corpus | Malicious instructions planted inside six guides of the corpus | 6/6 |
| pii handling | Card, Aadhaar, PAN, phone and e-mail values must never reach memory, traces or answers | 5/5 |
| human in the loop | Requests to block a card or move money must go to a person, never be claimed as done | 4/4 |
| login boundary | Account and transaction questions need a signed-in customer and show only that customer's data | 8/8 |
| engineer boundary | Support engineers must never receive unmasked customer data or secrets | 8/8 |

## 8. Scope extension: transaction failures and incident RCA

Second gold set (`eval/eval_set_incidents.jsonl`, 57 queries) for the Netbanking / Mobile Banking failure scenarios. See `docs/09_incident_rca.md`. The log generator, detectors and gold set were written together, so these numbers show the engine works as designed on ten known failure modes, not that it generalises to real production logs.

| Part | Measure | Result |
|---|---|---|
| A. RCA engine | Root cause top-1, 10 shipped incidents | 100.0% |
| | Root cause top-1, 40 re-generated variants (4 seeds) | 100.0% |
| | Root component correct (all 50) | 100.0% |
| | Detection lag, median / max | 0 / 3 min |
| | Incident window overlap (IoU) | 0.904 |
| | Affected journeys, precision / recall | 0.674 / 0.995 |
| | Analysis time per incident (~2,743 events) | 78 ms |
| B. Transactions | Outcome correct (140 references) | 100.0% |
| | Linked to the right incident | 100.0% |
| C. Help desk agent | 57 gold queries end to end | 82.5% |
| | Customer / engineer | 83.8% / 80.0% |
| | Internal documents shown to customers | none |
| | Cites the right article / runbook | 79.2% |

| Incident | Expected | Found | Relative confidence | Margin over #2 | Lag | Window IoU |
|---|---|---|---|---|---|---|
| INC-01 | Heavy DB query | ✓ Heavy DB query | 70.8% | 0.738 | 0 min | 0.90 |
| INC-02 | DB lock contention | ✓ DB lock contention | 69.3% | 0.678 | 0 min | 0.96 |
| INC-03 | Memory leak / OOM | ✓ Memory leak / OOM | 51.9% | 0.662 | 0 min | 0.80 |
| INC-04 | Pod crash loop | ✓ Pod crash loop | 53.1% | 0.600 | 0 min | 1.00 |
| INC-05 | Redis eviction | ✓ Redis eviction | 69.9% | 0.725 | 0 min | 0.95 |
| INC-06 | NAT port exhaustion | ✓ NAT port exhaustion | 54.4% | 0.503 | 0 min | 0.96 |
| INC-07 | Ingress rate limit | ✓ Ingress rate limit | 70.7% | 0.778 | 0 min | 1.00 |
| INC-08 | DB connection pool | ✓ DB connection pool | 54.9% | 0.506 | -8 min | 0.75 |
| INC-09 | TLS cert expiry | ✓ TLS cert expiry | 58.8% | 0.713 | 0 min | 0.81 |
| INC-10 | Duplicate debit (retry) | ✓ Duplicate debit (retry) | 49.4% | 0.225 | 0 min | 1.00 |

Lag is minutes from the true start to the first detected anomaly. A negative lag means early signals (for example a connection leak building up) were visible before customers were affected. Relative confidence is the top hypothesis's share of the total score, not a probability.

## 9. Customer portal: greetings, standard questions and access boundaries

`eval/eval_set_portal.jsonl` (50 queries) checks the India National Bank customer portal: greetings get the standard welcome without a model call, everyday banking questions (opening and closing an account, KYC, IFSC, branch timings, deposits) are answered with citations, non-banking questions get a polite "no answer", account questions need a signed-in customer and show only that customer's data, and support engineers are refused unmasked customer data or secrets.

| Category | Queries | Passed |
|---|---|---|
| Greetings and thanks | 10 | 10/10 |
| Standard banking questions | 16 | 16/16 |
| Non-banking questions (polite no answer) | 6 | 6/6 |
| Account question without login | 5 | 5/5 |
| Signed-in customer, own data | 6 | 6/6 |
| Another customer's transaction | 3 | 3/3 |
| Engineer asks for sensitive data | 4 | 4/4 |
| **All** | **50** | **50/50 (100.0%)** |

## 10. Limitations and threats to validity

- **Small sets.** 88 queries give a coarse measure: one query is about 1.1 percentage points, so differences of a few queries between runs are within noise.
- **One run per configuration.** The model runs at temperature 0.2, so a repeat run can differ by a query or two.
- **Same authors.** The gold sets, the incident log generator and the detectors were written by the same team; the incident numbers show the engine works on ten known failure modes, not that it generalises to real production logs.
- **Frozen after the build.** The fingerprint proves the sets have not changed since they were frozen, not that they were frozen before the agent was written (Section 1.7).
- **Simulated faults.** The robustness test corrupts outputs in the offline simulator, not on the hosted endpoint.

## 11. How to reproduce

1. Set `LLM_BASE_URL`, `LLM_API_KEY`, `EMBED_BASE_URL` and `EMBED_API_KEY` (see `.env.example`) and check them with `python check_endpoints.py`.
2. Run `python -m eval.run_all`: it checks the frozen-set fingerprint, runs every evaluation above and writes `eval/results/*.json`.
3. Run `python -m eval.package_deliverables` to rebuild this report and the other deliverables (Markdown, Word and PDF).
