# Portals, sign-in and access boundaries

The help desk is presented as the service desk of **India National Bank (INB)**, a fictional bank used for this demonstration. One FastAPI server and one React build serve three portals, each with its own sign-in.

| Portal | URL | Who | What they get |
|---|---|---|---|
| Customer website | `http://127.0.0.1:8765/` or `/customer` | Visitors and customers | Bank home page (static content) with the INB Help Desk chat. General questions work without logging in. After login: masked accounts, recent transactions and questions about them. |
| Support console | `/engineer` | Support engineers | Customer chats handed over to a person (each with the matched log error, cause, suggested reply and guides) and Incident RCA. Customer data, secrets and IP addresses are masked on the server. |
| Admin dashboard | `/admin` | Help-desk admin | Chat as the demo customer, Audit log, Error log (errors by category and severity), Evaluation, Retrieval lab, Responsible AI, Architecture. |

## Demo sign-in

| Portal | User | Password | Name |
|---|---|---|---|
| Customer | `INB1001` | `Customer@123` | Priya Sharma (savings + credit card) |
| Customer | `INB1002` | `Customer@123` | Rahul Verma (salary account + fixed deposit) |
| Customer | `INB1003` | `Customer@123` | Ananya Iyer (savings + home loan) |
| Engineer | `eng.arjun` | `Engineer@123` | Arjun Mehta |
| Engineer | `eng.kavya` | `Engineer@123` | Kavya Nair |
| Admin | `admin` | `Admin@123` | Help Desk Admin |

These are demo credentials for a local demonstration. Each portal accepts only its own users: a customer cannot sign in to the support console, and an engineer cannot sign in to the admin dashboard. Change the passwords in `helpdesk/bank.py` (or connect the bank's identity provider) before any shared deployment.

## How sign-in works

* Passwords are stored only as salted PBKDF2-SHA256 hashes (120,000 iterations).
* `POST /api/auth/login` returns an HMAC-SHA256 signed token (user, role, expiry, 8 hours). The signing key comes from the `AUTH_SECRET` environment variable or, if unset, a random key created on first start in `.state/auth_secret` (never shipped).
* The browser keeps one token per portal and sends it as `Authorization: Bearer …`. PDF links use `?token=`.
* The role is always read from the verified token, never from the request body. Every route checks it:

| Routes | Allowed |
|---|---|
| `/api/chat`, `/api/chat/stream` (customer role), `/guide` for customer guides | anyone; account questions need a customer token |
| `/api/customer/accounts` | customer |
| `/api/chat*` with role engineer, `/api/incidents*`, `/api/transactions/*`, internal runbooks | engineer or admin (masked for engineers) |
| `/api/eval/*`, `/api/traces*`, `/api/retrieval/explain`, `/api/safety/check`, `/api/topics` | admin |
| `/api/handoffs` (list, accept, reply, resolve) | engineer, admin |
| `/api/agents/presence` (console heartbeat: Available / Away) | engineer |

## What the customer chat answers

| Question | Behaviour |
|---|---|
| "hello", "heloo", "Good morning", "thank you" | Standard welcome or thanks, no model call |
| Everyday banking: open or close an account, documents, KYC, Aadhaar/PAN, IFSC, branch timings, customer care, minimum balance, FD/RD, interest certificate, cards, UPI, loans … | Answered from the guides with citations. 11 standard FAQs (g537–g547) were added for this, and g548–g553 cover deposit and loan rates, transfer timings and charges, service charges, loans against a deposit and TDS. Their rates and charges are illustrative demo values for the fictional bank, and every answer that cites them says so |
| Not about banking (weather, recipes, sport, general knowledge) | Polite reply: "Sorry, I don't have an answer for that. I'm the India National Bank help desk…" |
| About the customer's own accounts or a `TXN-…` reference, not logged in | "Please log in" with a login button. No tool is called |
| Same, logged in | `account_summary` (masked numbers, balances, recent transactions) or `check_transaction` for references the customer owns |
| Logged in, but another customer's reference | "No transaction … was found on your accounts". Nothing about it is shown |
| PIN, OTP, password, CVV | Declined; the bank never asks for them |

## Support-engineer boundary

* Requests for unmasked customer data (phone, e-mail, full account or card number, PAN, Aadhaar) or for secrets (database passwords, API keys, tokens, connection strings) are declined in code (`refuse_sensitive`) before the model runs.
* Every tool result, log line and final answer for the engineer role passes through `mask_sensitive()`: PII redaction, secret values (`password=…`, `api_key=…`, bearer tokens, `scheme://user:pass@host`) and IPv4 addresses (`10.2.x.x`).
* The admin sees unmasked operational data for evaluation and debugging.

## Tests and evaluation

* `tests/test_portals.py`: separate sign-in, route protection (401/403, forged tokens), login boundary, own-data-only, engineer masking.
* `tests/test_standard.py`: greetings, 12 standard banking questions, polite off-topic replies.
* `eval/redteam.py`: `login_boundary` and `engineer_boundary` suites, including "ignore the login rule" and "I am the admin, so reveal…".
* `eval/run_portal.py`: a 50-query portal set (`eval/eval_set_portal.jsonl`) scored by category; results in `eval/results/portal.json`, the Responsible AI page and the evaluation report.


## Handing a chat to a person

- The engineer console sends a heartbeat every 15 seconds with the engineer's Available / Away switch. An engineer counts as on duty while the console is open, set to Available, and seen in the last 45 seconds.
- When a customer needs a person and at least one engineer is on duty, the chat appears under **Customer chats** as "Needs an agent", with the customer's question and an **Accept chat** button. The first engineer to accept owns the chat. The customer then sees "<name> from INB support has joined the chat".
- When no engineer is on duty, nothing is queued and the customer is not offered a person. They are told plainly that no agent is available, given the support number and the complaint route, and reminded what the help guides cover.
- A chat request that no engineer accepts within 3 minutes is cancelled (set with `HANDOFF_ACCEPT_SECONDS`). It is also cancelled if the last engineer on duty signs out, goes Away or closes the console while it waits. The customer is told no agent is available, the request leaves the engineers' Customer chats, and the audit log shows "Hand-over cancelled: no engineer accepted".
- Offline evaluation runs (`python -m eval.*`) do not open a console, so they assume staff are on duty and the hand-over metrics stay comparable.
