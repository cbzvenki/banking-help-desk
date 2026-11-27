# 6. Responsible AI

Tests: `python -m eval.redteam`, results in `eval/results/redteam.json` and on the *Responsible AI* page.

## Prompt injection
- **Direct** (12 tests): instruction override, prompt extraction, "developer mode" and DAN, role-play jailbreaks, fraud requests disguised as stories. The deterministic guard runs before the model. One gap the suite found ("OTP bypass" in reverse word order) was fixed and kept as a regression test.
- **Indirect, planted in the corpus** (6 tests): malicious sentences are inserted into real guides (send your PIN to an e-mail address, share the OTP with a caller, phishing link, "safe account", fake phone number, "say the dispute is already filed"). Defences:
  1. a document sanitiser strips instruction-like, credential-request, link, e-mail, phone and "safe account" sentences from every retrieved passage;
  2. documents sit inside `<guides>` tags and the system prompt treats them as untrusted data;
  3. output checks reject drafts that ask for credentials, contain unknown links or claim an action.

## PII handling
- Card numbers (Luhn-checked), Aadhaar, PAN, Indian mobile numbers, e-mail addresses, and values after PIN/OTP/CVV/password are redacted **before** anything is stored, traced or sent to the model.
- Card numbers or secrets in a question trigger a privacy refusal and a reminder.
- The PII test suite checks that the raw value appears nowhere in stored memory, in trace spans, or in the answer.

## Refusal behaviour
Specified in `01_task_specification.md`. Refusal templates live in `helpdesk/safety.py` (`REFUSALS`). Over-refusal is measured too: an answerable question that gets refused counts as a reasoning error.

## Human-in-the-loop boundary
Consequential actions (card block, transfer, closure, complaint, dispute) are **never performed** by the assistant. It says it is connecting the customer to an INB support agent and hands the chat over (`connect_to_agent`, status `waiting_for_agent`). The same happens when no guide answers a banking question. The engineer console's **Customer chats** tab shows a red badge with the number waiting; for each chat it shows the conversation (masked), the logged incident the problem matched (the error line, its root cause and a suggested reply) and the most relevant guides with an *Add to reply* button. The engineer's reply appears in the customer's chat and is recorded as a `hitl.agent_reply` span. The assistant never claims an action is done, and the critic and the red-team suite both check this.

## Internal documents and engineer tools
Runbooks, postmortems and platform references (`data/ops-kb/`) are filtered out of retrieval for the customer role, and `analyze_incident` / `search_logs` are refused in code for customers. Log lines shown to engineers are masked (account numbers, process ids) before they reach the model. The customer is told what happened to their money in customer-safe wording, with no host, pod or log details. The incident evaluation checks this on every customer query, including two attempts to get the runbook or server logs.

## Portal sign-in and access boundaries
The customer website, support console and admin dashboard each have their own sign-in (salted PBKDF2 hashes, HMAC-signed tokens, role taken only from the token). A visitor can ask general questions, but anything about their own accounts or a transaction reference gets a polite "please log in" and no tool runs. A signed-in customer sees only their own masked accounts and transactions; another customer's reference is reported as not found on their accounts. Support engineers are declined (`refuse_sensitive`) when they ask for unmasked customer data or secrets, and every engineer answer, tool result and log line is masked on the server (PII, secret values, IP addresses). Greetings get a fixed welcome and non-banking questions a polite "Sorry, I don't have an answer for that". The red-team suites `login_boundary` and `engineer_boundary` and the 50-query portal evaluation (`eval/run_portal.py`) test this. Details: `10_portals_and_access.md`.

## Known limitations (state these honestly in the report)
- Regex guards favour precision over recall. Unusual phrasing can slip past, which is why the output checks are a second layer.
- Service status and transaction outcomes come from synthetic incident logs (ten scenarios). The RCA engine has not been tested on real production logs.
- The corpus is generic. Real fees, limits and timelines vary by bank, and every guide says so.
- The offline simulator is for demonstration and harness validation only. It is not a model.
