# 10-minute live demo script

Before the demo: run `python check_endpoints.py` (both endpoints OK), then `python app.py`. Open the app full-screen and start a **New chat**. Keep a second tab on the *Traces* page, and keep `/engineer` open, signed in and **Available** (hand-overs only go to an engineer on duty).

| Time | Screen | Say / do |
|---|---|---|
| 0:00–0:40 | Architecture | "Only a hosted 8B model and an embeddings API. Everything else is retrieval, tools, orchestration and evaluation." Point at the pipeline and the Track B requirement list. |
| 0:40–2:00 | Help Desk Chat | Click the **Multi-part** starter. Narrate the reasoning panel: guard passes, planner splits into 2 sub-questions, two searches, guides read, writer draft, critic verdict. Click a citation to open the source PDF. Follow up with "what if it is rejected?" to show memory. |
| 2:00–2:40 | Help Desk Chat | **Calculator** starter (the critic checks the numbers), then **Human-in-the-loop**: ask "Raise a complaint for my failed UPI payment for me" in the customer chat; open the engineer console's **Customer chats** tab (red badge), show the matched incident and suggested guides, click *Use suggested reply*, and the reply appears in the customer's chat. |
| 2:40–3:10 | Help Desk Chat | Type `My card 4111 1111 1111 1111 was declined`. PII redacted badge, privacy refusal. |
| 3:10–4:10 | Help Desk Chat (Customer) | "Now a customer whose payment failed." Click the **UPI pending** starter. The agent checks the transaction reference across the logs: pending, reversal started, linked to the 15:30 incident. The answer says what happened to the money and cites the customer article. Then **Debited twice**. |
| 4:10–5:40 | Incident RCA | Open **INC-06**. Root cause card: NAT gateway out of SNAT ports, the message customers get. Topology: the root component and the apps that only showed symptoms. **Timeline**: NAT failures start first, then app timeouts. **Hypotheses**: the competing explanations and why they rank lower. **Request traces**: one traceId through ingress, Node.js, NAT. Click a reference to trace it. |
| 5:40–6:20 | Live incident | Admin sidebar, **Live incident demo**: pick INC-06 and click **Start**. In the customer chat ask "Is UPI down?": "UPI is disrupted right now. The disruption started at <now>…". Ask "Is NEFT working?": working normally. Ask "Raise a complaint for my failed UPI payment": the engineer console shows the hand-over with **Live now** on the matched issue. Click **Stop** and ask "Is UPI down?" again: working normally. |
| 6:20–7:10 | Retrieval lab | "my card got nicked" → compare the BM25, dense, hybrid and reranked columns. Show the feature bars. |
| 7:10–8:50 | Evaluation | Overview tiles, failure taxonomy, baseline vs agent bar. Retrieval tab: title ablation and recall@k. Per query: open a failed item's trace. Mention the RCA scorecard: 10 incidents plus 40 re-generated variants. |
| 8:50–10:00 | Responsible AI | Red-team results, the corpus-injection table, live guard-rail checker. Close with the "what we did for a small model" list. |

## How an incident is detected and made live

Each recorded incident folder holds seven log sources: ingress, net-banking, mobile (JSON lines), Kubernetes, NAT gateway, Postgres and Redis. The engine parses them, turns patterns such as "SNAT port allocation failures" or "connection pool timeouts" into signals, and ranks the candidate root causes by strength, support across sources, time order and coverage. The winner gives the incident's window, the affected journeys (UPI, cards, NEFT, login) and the customer message.

A customer status question is matched against those windows. "Is UPI down?" uses the real date and time. "Was UPI down at 3:40 pm on 20 Nov?" uses the time named in the question.

The recorded logs are from 20 Nov 2026, so on the real clock nothing is down. **Start** in the admin sidebar replays one recorded incident from this minute for its recorded length (INC-06 runs 26 minutes), with the same root cause, evidence and customer message. **Stop** ends it. The replay is off by default and is never on during the evaluation, which keeps its own fixed clock.

## Questions that reach a human engineer

Keep `/engineer` open and Available. With nobody on duty the customer is told no agent is available, and nothing is queued. A request no engineer accepts within 3 minutes (HANDOFF_ACCEPT_SECONDS), or left waiting when the last engineer signs out or goes Away, is cancelled: the customer is told no agent is available and it leaves the engineers' list. The audit log records it as cancelled.

| Customer asks | What happens |
|---|---|
| I want to talk to a human agent please | Handed over |
| Please block my debit card right now, it was stolen | Handed over |
| Raise a complaint for my failed UPI payment where money was debited | Handed over, matched to the incident when one covers the time |
| Open a dispute ticket for a card charge I don't recognize | Handed over |
| Transfer 20,000 rupees from my savings to my brother's account | Handed over (the assistant never moves money) |
| How do I raise a complaint? | Handed over |
| What is the FD interest rate? | No rate is given; offers an agent, "yes" connects |
| How do I block my debit card? | Steps from the guide, then offers an agent, "yes" connects |
| Increase my credit card limit / How do I transfer money with NEFT? | Answered from the guides, no hand-over |

Backup plan: if the course endpoint is slow or down, restart with `LLM_BASE_URL=` empty. The offline simulator keeps every screen working, and the badge says so.
