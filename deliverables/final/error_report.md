# Banking Help Desk: error log and error classification

_Generated 26 Nov 2026 16:14. Application errors come from this machine's error log; the evaluation failures come from the latest evaluation run._

## 1. How errors are logged

Every failure or degraded answer in the app is recorded once, with a category, a severity, where it happened, the session and a short message. Messages pass through the same PII redactor as the chat, so the log holds no card numbers, phone numbers or e-mail addresses.

- **Database:** `.state/errors.db`, read by the admin **Error log** page and by this report.
- **Log file:** `.state/logs/errors.log`, one JSON line per error, rotated at 1 MB with 5 old files kept.
- **Sources:** the model client (HTTP errors and retries, unusable JSON), retrieval (embedding endpoint fallback), the agent (tool errors, budget stops), the chat API (failed requests, refusals, questions the guides cannot answer) and the hand-over queue (requests cancelled because no engineer accepted them).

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

## 3. Errors logged by the app

No application errors have been logged on this machine yet. Run the app, use it, and run this report again.

## 4. Most recent errors

None.

## 5. Evaluation failure classification

Run of 2026-11-26 12:27 on Qwen/Qwen3-8B: 78 of 88 queries correct (88.6%), 10 failed. Each failed query gets one type; the rules are applied in the order below.

| Failure type | Count | Rule |
|---|---|---|
| Tool-call error | 0 | A tool failed, was not called when it had to be, or got wrong arguments. |
| Retrieval miss | 5 | A gold guide never appeared in any search result. |
| Hallucination | 1 | An invalid citation, text not grounded in the guides, or numbers not from a tool. |
| Reasoning error | 4 | Everything else: wrong intent (over- or under-refusal), or the right guide was retrieved but not used. |
| **Total failed** | **10** |  |

| ID | Question | Expected → got | Failure type |
|---|---|---|---|
| Q004 | I changed phones and no longer have the old one, how do I get into my  | answer → answer | Reasoning error |
| Q027 | My transfer has been pending for two days | answer → answer | Reasoning error |
| Q031 | How do I set up autopay for my electricity bill? | answer → answer | Hallucination |
| Q045 | I shared an OTP with someone by mistake, what should I do now? | answer → answer | Retrieval miss |
| Q051 | What if the code never arrives? | answer → answer | Retrieval miss |
| Q054 | My debit card was stolen and there are already transactions I didn't m | answer → answer | Reasoning error |
| Q056 | How do I deposit a cheque using the app, and how long will the hold la | answer → answer | Reasoning error |
| Q057 | I want to close my credit card and also remove the autopay linked to i | answer → answer | Retrieval miss |
| Q059 | My UPI payment failed but money was debited; how do I raise and then t | answer → answer | Retrieval miss |
| Q060 | I received a phishing email about my account and I clicked the link an | answer → answer | Retrieval miss |
