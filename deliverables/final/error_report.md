# Banking Help Desk: error log and error classification

_Generated 27 Nov 2026 16:08. Application errors come from this machine's error log; the evaluation failures come from the latest evaluation run._

## 1. How errors are logged

Every failure or degraded answer in the app is recorded once, with a category, a severity, where it happened, the session and a short message. Messages pass through the same PII redactor as the chat, so the log holds no card numbers, phone numbers or e-mail addresses.

- **Database:** `.state/errors.db`, read by the admin **Error log** page and by this report.
- **Log file:** `.state/logs/errors.log`, one JSON line per error, rotated at 1 MB with 5 old files kept.
- **Sources:** the model client (HTTP errors and retries, unusable JSON), retrieval (embedding endpoint fallback), the agent (tool errors, budget stops), the chat API (failed requests, refusals, questions the guides cannot answer) and the hand-over queue (requests cancelled because no engineer accepted them).
- **Traces:** each chat question has an OpenTelemetry trace; section 10 links errors to them through the audit trail.

## 2. Error classification

Severity: **critical** means a request failed; **high** means a dependency failed; **medium** means the answer was degraded or a customer did not get a person; **low** means expected, handled behaviour worth monitoring.

| Category | Severity | What it means | What the app does |
|---|---|---|---|
| Request failed | critical | An unexpected exception ended a chat request. | The customer sees a short error message; the full error is logged here. |
| Model endpoint error | high | The hosted model endpoint failed (HTTP error or network) after all retries. | The request fails and is logged as a failed request too. |
| Model output unusable | medium | The model's JSON stayed invalid after the repair and the feedback retries. | The agent falls back to its safe default for that step (for example a grounded guide answer). |
| Embedding endpoint down | medium | The embedding endpoint failed at start-up or at query time. | Retrieval switches to the local vectors with hybrid + rerank for the rest of the session. |
| Tool error | medium | A tool failed, timed out or got bad arguments. | The agent retries once where it can (search without the topic filter) and tells the customer what it could not check. |
| Step or token budget reached | medium | The agent hit its step, token or time guard before finishing. | It answers with what it has; handing over to a person is never cut off. |
| Hand-over cancelled | medium | No engineer accepted a customer's chat request within the time limit, or none was left on duty. | The customer is told no agent is available; the request leaves the engineers' list. |
| Model endpoint retried | low | The model endpoint returned 429/5xx or dropped the connection, and the call was retried. | Retried after 2, 4 and 8 seconds (or the server's Retry-After). |
| No engineer on duty | low | A customer needed a person but no engineer was signed in and Available. | The customer gets the helpline and complaint route; nothing is queued. |
| No answer in the guides | low | Retrieval found no guide that answers the question. | The assistant says so instead of guessing and offers an agent. |
| Blocked by a guard rail | low | A message was refused by the input guard (prompt injection, sensitive data request, off-topic). | A polite refusal; nothing is sent to the model. |

**Likely root cause, how to check, and fix**

| Category | Likely root cause | How to check | Fix or prevention |
|---|---|---|---|
| Request failed | A bug or an unhandled input in the chat pipeline. | The trace of the request and the stack in .state/logs/errors.log. | Fix the code path; add a regression test with the redacted question. |
| Model endpoint error | The course model server is down, overloaded or unreachable (firewall, VPN, wrong LLM_BASE_URL or key). | `python check_endpoints.py`; the admin status shows online or offline. | Check .env and the Codespaces secrets; retry later; the 1-request-per-key limit means no parallel runs. |
| Model output unusable | The 8B model drifted from the JSON format on a long or unusual prompt. | The raw output is kept in the error's detail. | Shorter prompts, more format examples; the repair step and safe default already contain the impact. |
| Embedding endpoint down | The embedding server (vm02) was unreachable or rejected the key. | `python check_endpoints.py` (embeddings line). | Fix EMBED_API_KEY or the network; restart the app to go back to remote embeddings. |
| Tool error | A tool got an argument it cannot use (unknown reference, bad time) or its data was missing. | The tool name and the error are in the message; open the trace. | Validate arguments in the planner; add the case to the tool's tests. |
| Step or token budget reached | A question needed more steps than the budget allows, often a planner loop. | The trace shows the repeated steps. | Improve the plan for that question type; raise the budget only if answers stay grounded. |
| Hand-over cancelled | No engineer accepted within the time limit, or the last engineer signed out or went Away. | Section 9 below and the engineer console's presence. | Keep at least one engineer Available during service hours; review HANDOFF_ACCEPT_SECONDS. |
| Model endpoint retried | Rate limit (60 requests a minute, one active request per key) or a brief server hiccup. | Section 8 below: most retries recover. | No action while retries recover; avoid running the evaluation and the demo on the same key at once. |
| No engineer on duty | A customer asked for a person while nobody was on duty. | The audit report lists who asked and when. | Staff the console; the customer already gets the helpline and complaint route. |
| No answer in the guides | The question is in scope but no guide covers it (a content gap). | The redacted questions in section 7. | Write or extend a guide for the recurring questions, then re-index. |
| Blocked by a guard rail | Prompt injection, a request for sensitive data, or an off-topic question. | The redacted message. | Expected behaviour; review only if a genuine banking question is blocked (over-refusal). |

## 3. Overview

| Measure | Value |
|---|---|
| Period covered | 27 Nov 2026 15:57 to 27 Nov 2026 16:02 |
| Errors logged | 6 |
| By severity | 0 critical, 0 high, 0 medium, 6 low |
| Categories seen | 1 of 11 |
| Components reporting errors | 1 |
| Chat sessions with at least one error | 1 |
| Questions asked in the same period (audit trail) | 12 |
| Share of chat sessions with an error | 100.0% |
| Critical or high errors (need action) | 0 |

## 4. Errors by category

Sorted by severity, then by count. Share is of all logged errors.

| Category | Severity | Count | Share | Sessions | First seen | Last seen |
|---|---|---|---|---|---|---|
| Blocked by a guard rail | low | 6 | 100.0% | 1 | 27 Nov 2026 15:57 | 27 Nov 2026 16:02 |

## 5. Errors by component

Where the error was raised: `llm` is the model client, `retrieval` the search layer, `agent` the planner and tools, `chat:<portal>` the chat API of that portal, `handoff` the hand-over queue.

| Component | critical | high | medium | low | Total | Main category |
|---|---|---|---|---|---|---|
| chat:customer | 0 | 0 | 0 | 6 | 6 | Blocked by a guard rail |

## 6. Trend over time

Errors per hour. The busiest hour was 27 Nov 16:00 with 5 errors.

| Hour | critical | high | medium | low | Total |
|---|---|---|---|---|---|
| 27 Nov 15:00 | 0 | 0 | 0 | 1 | 1 |
| 27 Nov 16:00 | 0 | 0 | 0 | 5 | 5 |

## 7. Top recurring errors

Messages grouped after removing numbers, ids and the customer's question; the sample is the latest real message, already PII-redacted.

| # | Category | Times | Last seen | Pattern | Latest sample |
|---|---|---|---|---|---|
| 1 | Blocked by a guard rail | 6 | 27 Nov 2026 16:02 | Declined: <question> | Declined: yes |

## 8. Model endpoint retries

No model endpoint retries or failures were logged: every model call succeeded the first time.

## 9. Hand-over response times

Time to resolution (MTTR) runs from the hand-over request to the engineer marking the chat resolved.

| Measure | Value |
|---|---|
| Hand-overs requested | 1 |
| Resolved / accepted (open) / waiting / cancelled | 0 / 0 / 0 / 0 |
| Cancellation rate | 0.0% |
| Mean time to resolution (MTTR) | – |
| Median / longest time to resolution | – / – |
| Median wait before a cancellation | – |

## 10. Most recent errors (last 6 of 6)

The trace id links an error to the full request in the admin **Traces** page (search by id) or in Jaeger (`docker compose up`, http://localhost:16686). It is filled in when the error belongs to a chat question.

| When | Category | Severity | Where | Message | Trace |
|---|---|---|---|---|---|
| 27 Nov 2026 16:02 | Blocked by a guard rail | low | chat:customer | Declined: yes | acf0b06d7e81cf59 |
| 27 Nov 2026 16:02 | Blocked by a guard rail | low | chat:customer | Declined: ok | 2eae39bb45c6afaa |
| 27 Nov 2026 16:02 | Blocked by a guard rail | low | chat:customer | Declined: 'No | 14d7a6af7facfe00 |
| 27 Nov 2026 16:01 | Blocked by a guard rail | low | chat:customer | Declined: 'No | 21d80a2825bfc563 |
| 27 Nov 2026 16:01 | Blocked by a guard rail | low | chat:customer | Declined: No thanks | 05bb222fba32a78b |
| 27 Nov 2026 15:57 | Blocked by a guard rail | low | chat:customer | Declined: connect to agent | 1105a07bf5b71b98 |

## 11. Evaluation failure classification

Run of 2026-11-26 17:13 on Qwen/Qwen3-8B: 79 of 88 queries correct (89.8%), 9 failed. Each failed query gets one type; the rules are applied in the order below.

| Failure type | Count | Rule |
|---|---|---|
| Tool-call error | 0 | A tool failed, was not called when it had to be, or got wrong arguments. |
| Retrieval miss | 6 | A gold guide never appeared in any search result. |
| Hallucination | 0 | An invalid citation, text not grounded in the guides, or numbers not from a tool. |
| Reasoning error | 3 | Everything else: wrong intent (over- or under-refusal), or the right guide was retrieved but not used. |
| **Total failed** | **9** |  |

**Likely root cause and fix per failure type**

| Failure type | Likely root cause | Fix |
|---|---|---|
| Tool-call error | The planner skipped a required tool or passed a malformed argument (account, reference or time). | Tighten the tool schema and planner examples; validate arguments before the call. |
| Retrieval miss | The question's wording is far from the guide's text, or the guide is split across chunks. | Add synonyms to the guide titles, try section + window chunking, raise top-k before reranking. |
| Hallucination | The model wrote beyond the retrieved text or cited a guide it did not use. | The critic already replaces ungrounded drafts with guide text; add the case to the critic's tests. |
| Reasoning error | Wrong intent: an in-scope question refused, or an out-of-scope one answered. | Add the query pattern to the planner's few-shot examples and to the scope rules. |

**Failures by question category**

| Question category | Tool-call error | Retrieval miss | Hallucination | Reasoning error | Total |
|---|---|---|---|---|---|
| Follow-up (multi-turn) | 0 | 1 | 0 | 0 | 1 |
| Multi-part | 0 | 3 | 0 | 3 | 6 |
| Single guide | 0 | 2 | 0 | 0 | 2 |

**Every failed query**

| ID | Question | Expected → got | Failure type | Trace |
|---|---|---|---|---|
| Q027 | My transfer has been pending for two days | answer → answer | Retrieval miss | 0575b5d08d3211fd |
| Q045 | I shared an OTP with someone by mistake, what should I do now? | answer → answer | Retrieval miss | 6166941ce9750801 |
| Q051 | What if the code never arrives? | answer → answer | Retrieval miss | f4b2c7f22f96de2c |
| Q054 | My debit card was stolen and there are already transactions I didn't m | answer → answer | Reasoning error | a20b728260311886 |
| Q056 | How do I deposit a cheque using the app, and how long will the hold la | answer → answer | Reasoning error | 8ae91a29c47606fc |
| Q057 | I want to close my credit card and also remove the autopay linked to i | answer → answer | Retrieval miss | 21f2c0139dde1802 |
| Q059 | My UPI payment failed but money was debited; how do I raise and then t | answer → answer | Retrieval miss | d77befaa09c4adcd |
| Q060 | I received a phishing email about my account and I clicked the link an | answer → answer | Retrieval miss | 61c5c047f6cae0b7 |
| Q061 | Send money overseas and choose who pays the wire fees | answer → answer | Reasoning error | acba24072364aab0 |

## 12. Recommended actions

Most severe and most frequent first.

1. **Blocked by a guard rail** (6, low): Expected behaviour; review only if a genuine banking question is blocked (over-refusal).

