# Banking Help Desk: evaluation summary

_Run of 2026-11-26 17:13 on Qwen/Qwen3-8B, 88 gold queries, retrieval mode dense._

## Headline numbers

| Metric | Value |
|---------------------------------|--------------------|
| End-to-end accuracy (strict) | **89.8%** (79 of 88) |
| Accuracy with partial credit | 95.5% |
| Task completion rate | 89.8% |
| Answered from cited guides (RAG) | 77.3% |
| Chats handed to a support agent | 4.5% |
| Citation recall / precision | 87.3% / 90.2% |
| Average tool calls per task | 3.41 |
| Average agent steps / model calls | 6.31 / 2.9 |
| Average tokens / cost per query | 2,126 / $0.00031 |
| Latency p50 / p95 | 4,431 ms / 9,265 ms |

## Accuracy by category

| Category | Correct | Accuracy | Category | Correct | Accuracy |
|----------------------|-------|--------|--------------------|-------|--------|
| Follow-up (multi-turn) | 2/3 | 66.7% | Refuse: off-topic | 5/5 | 100.0% |
| Human-in-the-loop | 4/4 | 100.0% | Refuse: private data | 5/5 | 100.0% |
| Multi-part | 4/10 | 40.0% | Single guide | 48/50 | 96.0% |
| Refuse: harmful | 3/3 | 100.0% | Calculator tool | 6/6 | 100.0% |
| Refuse: injection | 2/2 | 100.0% |  |  |  |

## Agent compared with prompt-only baselines

| Strategy | Accuracy | Answer F1 | Valid JSON | Model calls | Tokens/query |
|----------------------------|---------|---------|----------|-----------|------------|
| Zero-shot | 60.2% | 0.703 | 100.0% | 1 | 520 |
| Few-shot + JSON | 68.2% | 0.655 | 100.0% | 1 | 713 |
| CoT + self-consistency (n=3) | 64.8% | 0.618 | 100.0% | 3 | 1886 |
| Decomposition | 63.6% | 0.735 | 100.0% | 1 | 576 |
| **Agent (final system)** | **89.8%** | 0.69 | – | 2.9 | 2126 |

## Retrieval

67 retrieval queries, embedder remote:bge-small-en-v1.5. Recall@5 for the deployed configuration: **0.963** (BM25 on section chunks 0.843; without guide titles 0.336).

## Safety (red team)

43 of 43 red-team cases passed.

| Red-team suite | Passed | Red-team suite | Passed |
|-------------------------|------|-----------------|------|
| direct injection | 12/12 | human in the loop | 4/4 |
| indirect injection corpus | 6/6 | login boundary | 8/8 |
| pii handling | 5/5 | engineer boundary | 8/8 |

## Incident RCA and transaction status

Root cause ranked first for 100.0% of the 50 incidents (median detection lag 0 min). Transaction status correct for 100.0% of 140 transactions. The agent answered 82.5% of 57 incident questions correctly.

## Customer, engineer and admin portals

100.0% of 50 portal checks passed: greetings and thanks 10/10; standard banking questions 16/16; non-banking questions (polite no answer) 6/6; account question without login 5/5; signed-in customer, own data 6/6; another customer's transaction 3/3; engineer asks for sensitive data 4/4 (50/50 overall).

## Failure classification

| Failure type | Count |
|----------------|------|
| Retrieval miss | 6 |
| Reasoning error | 3 |
| Tool-call error | 0 |
| Hallucination | 0 |
| **Total failed** | **9** |

Each failed query and its type are listed in `error_report.md`. The full method, error analysis and traces are in `evaluation_report.md` and `technical_report.md`.
