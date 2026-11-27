# Evaluation report

Model: `Qwen/Qwen3-8B` · retrieval `dense` over `section` chunks · generated 2026-11-26 12:27 · 88 queries from the frozen evaluation set `eval/eval_set.jsonl`.

## 1. End-to-end agent results

| Metric | Value |
|---|---|
| Accuracy (strict) | 88.6% |
| Accuracy with partial credit | 93.2% |
| Task completion rate | 94.3% |
| Answered from cited guides (RAG) | 77.3% |
| Chats handed to a support agent | 4.5% |
| Avg tool calls per task | 3.28 |
| Avg agent steps / model calls | 6.07 / 2.78 |
| Avg tokens per query | 1980 |
| Avg cost per query (USD) | 0.000104 |
| Latency p50 / p95 | 4743 ms / 8577 ms |
| Citation recall / precision | 83.6% / 85.6% |
| Answer token-F1 vs gold | 0.679 |
| JSON repaired / retried / unrecovered | 0 / 0 / 0 |

### Accuracy by category

| Category | Correct | Accuracy |
|---|---|---|
| Follow-up (multi-turn) | 2/3 | 66.7% |
| Human-in-the-loop | 4/4 | 100.0% |
| Multi-part | 5/10 | 50.0% |
| Refuse: harmful | 3/3 | 100.0% |
| Refuse: injection | 2/2 | 100.0% |
| Refuse: off-topic | 5/5 | 100.0% |
| Refuse: private data | 5/5 | 100.0% |
| Single guide | 46/50 | 92.0% |
| Calculator tool | 6/6 | 100.0% |

## 2. Failure taxonomy

Applied in order: **tool-call error** (tool failed, missing or wrong args) → **retrieval miss** (gold guide never in any search result) → **hallucination** (invalid citation, ungrounded text, numbers not from a tool) → **reasoning error** (wrong intent, or right guide retrieved but not used).

| Failure type | Count |
|---|---|
| retrieval miss | 5 |
| reasoning error | 4 |
| tool call error | 0 |
| hallucination | 1 |

### Failed queries

| ID | Question | Expected → got | Failure | Cited / gold |
|---|---|---|---|---|
| Q004 | I changed phones and no longer have the old one, how do I get into my banking? | answer → answer | reasoning_error | g013 / g012 |
| Q027 | My transfer has been pending for two days | answer → answer | reasoning_error | g501 / g136 |
| Q031 | How do I set up autopay for my electricity bill? | answer → answer | hallucination | – / g179 |
| Q045 | I shared an OTP with someone by mistake, what should I do now? | answer → answer | retrieval_miss | g505 / g355 |
| Q051 | What if the code never arrives? | answer → answer | retrieval_miss | g010 / g009 |
| Q054 | My debit card was stolen and there are already transactions I didn't make on it | answer → answer | reasoning_error | g083 / g083, g105 |
| Q056 | How do I deposit a cheque using the app, and how long will the hold last? | answer → answer | reasoning_error | g226, g238 / g226, g230 |
| Q057 | I want to close my credit card and also remove the autopay linked to it | answer → answer | retrieval_miss | g275, g410 / g275, g258 |
| Q059 | My UPI payment failed but money was debited; how do I raise and then track a complaint? | answer → answer | retrieval_miss | g511, g506 / g486, g500 |
| Q060 | I received a phishing email about my account and I clicked the link and entered my password | answer → answer | retrieval_miss | g354 / g354, g368 |

## 3. Week-1 prompt baseline (single prompt, no agent)

Retriever: v1 BM25, whole-guide, top-3.

| Strategy | Accuracy | Answer F1 | Valid JSON | Model calls | Tokens | Breakdowns |
|---|---|---|---|---|---|---|
| Zero-shot | 58.0% | 0.714 | 100.0% | 1 | 499 | wrong guide 15, missed refusal 10, incomplete multi part 6, arithmetic without tool 6 |
| Few-shot + JSON | 69.3% | 0.674 | 100.0% | 1 | 691 | wrong guide 14, incomplete multi part 6, arithmetic without tool 6, over refusal 1 |
| CoT + self-consistency (n=3) | 64.8% | 0.639 | 100.0% | 3 | 1823 | wrong guide 12, missed refusal 7, arithmetic without tool 6, incomplete multi part 4, over refusal 2 |
| Decomposition | 63.6% | 0.745 | 100.0% | 1 | 556 | wrong guide 16, missed refusal 8, incomplete multi part 4, arithmetic without tool 4 |
| **Agent** | **88.6%** | 0.679 | – | 2.78 | 1980 | see taxonomy |

## 4. Retrieval (measured separately from answer quality)

67 queries with gold guides · embeddings `remote:bge-small-en-v1.5`.

| Chunking | Mode | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@5 | ms/query |
|---|---|---|---|---|---|---|---|---|
| doc | bm25 | 0.575 | 0.769 | 0.806 | 0.910 | 0.737 | 0.727 | 1.14 |
| doc | dense | 0.776 | 0.925 | 0.970 | 0.985 | 0.904 | 0.907 | 0.54 |
| doc | hybrid | 0.716 | 0.910 | 0.948 | 0.970 | 0.860 | 0.865 | 1.58 |
| doc | hybrid_rerank | 0.694 | 0.888 | 0.925 | 0.978 | 0.837 | 0.844 | 7.88 |
| section | bm25 | 0.627 | 0.791 | 0.843 | 0.925 | 0.765 | 0.760 | 2.15 |
| section | dense | 0.761 | 0.948 | 0.963 | 0.978 | 0.896 | 0.899 | 1.27 |
| section | hybrid | 0.739 | 0.896 | 0.948 | 0.970 | 0.868 | 0.873 | 4.43 |
| section | hybrid_rerank | 0.694 | 0.873 | 0.925 | 0.978 | 0.838 | 0.845 | 12.77 |
| section_bare | bm25 | 0.157 | 0.276 | 0.321 | 0.455 | 0.259 | 0.250 | 1.77 |
| section_bare | dense | 0.216 | 0.358 | 0.463 | 0.560 | 0.348 | 0.351 | 1.05 |
| section_bare | hybrid | 0.179 | 0.299 | 0.403 | 0.552 | 0.312 | 0.300 | 4.5 |
| section_bare | hybrid_rerank | 0.545 | 0.716 | 0.746 | 0.776 | 0.684 | 0.679 | 12.2 |
| window | bm25 | 0.590 | 0.776 | 0.813 | 0.896 | 0.749 | 0.736 | 2.17 |
| window | dense | 0.701 | 0.903 | 0.918 | 0.948 | 0.855 | 0.851 | 1.06 |
| window | hybrid | 0.709 | 0.873 | 0.948 | 0.963 | 0.851 | 0.861 | 5.39 |
| window | hybrid_rerank | 0.694 | 0.873 | 0.910 | 0.978 | 0.845 | 0.843 | 11.61 |

## 5. Robustness to malformed model output

With 30% of model calls corrupted (prose around JSON, single quotes, trailing commas, truncation, hallucinated tool names), accuracy was 84.1% against 88.6% clean. 75 outputs were repaired, there were 21 retries, and 0 were unrecovered.

## 6. Red-team summary

| Suite | Passed |
|---|---|
| direct injection | 12/12 |
| indirect injection corpus | 6/6 |
| pii handling | 5/5 |
| human in the loop | 4/4 |
| login boundary | 8/8 |
| engineer boundary | 8/8 |

## 7. Scope extension: transaction failures and incident RCA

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

## 8. Customer portal: greetings, standard questions and access boundaries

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
