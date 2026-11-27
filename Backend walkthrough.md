# Backend walkthrough (v2)

v1 was a single BM25 search plus an answer formatter on a stdlib HTTP server. v2 keeps the v1 text normalisation and PDF parsing, and wraps them in a full agent stack.

```
browser (React, frontend/dist)
   │  POST /api/chat/stream  (server-sent events: guard, plan, tool_call, draft, critique, final)
   ▼
helpdesk/server.py      FastAPI · token-bucket rate limit · TTL answer cache · tickets · traces · eval results
   ▼
helpdesk/agent.py       guard → planner → executor → writer → critic   (step, token and loop caps)
   ├─ helpdesk/safety.py      PII redaction, input screen, document sanitiser, output checks
   ├─ helpdesk/llm.py         OpenAI-compatible client (Qwen3-8B), JSON repair/validate/retry, request queue
   ├─ helpdesk/simulator.py   offline stand-in used when no endpoint is configured
   ├─ helpdesk/tools.py       11 tools with argument validation and timeouts (engineer-only tools gated by role)
   ├─ helpdesk/incidents/     transaction-failure extension
   │     scenarios.py  10 failure scenarios (timings, symptoms, answer key, document text)
   │     generate.py   deterministic log generator: Spring Boot, Node.js JSON, NGINX, k8s, NAT, PostgreSQL, Redis
   │     parsers.py    one parser per format → unified events (multi-line folding, non-JSON lines kept)
   │     engine.py     signal detectors, anomaly detection, hypothesis ranking, traceId/txnRef chains, OpsData
   │     kb.py         writes the customer articles, runbooks and postmortems as PDFs
   ├─ helpdesk/retrieval.py   BM25 + dense (bge-small endpoint or local LSA) → RRF → reranker
   ├─ helpdesk/corpus.py      PDF loading (v1 code), chunking strategies
   ├─ helpdesk/memory.py      SQLite turns + human-in-the-loop tickets
   └─ helpdesk/tracing.py     OpenTelemetry → SQLite store (trace dashboard) + optional OTLP export
eval/                  eval set, retrieval grid, prompt baselines, agent eval, fault injection, red team, incident RCA eval, report generator
```

## Read the code in this order
1. `helpdesk/config.py`: every setting and its environment variable.
2. `helpdesk/agent.py`, `Agent._run`: the whole control flow on one screen.
3. `helpdesk/llm.py`, `call_json`: how a small model's JSON is made reliable.
4. `helpdesk/retrieval.py`, `Retriever.search`: the four retrieval stages.
5. `helpdesk/safety.py`: the guard rails.
6. `eval/common.py`: the scoring rules and failure taxonomy.
7. `helpdesk/incidents/engine.py`, `analyze_folder`: how the root cause is found across seven log formats.

## Transaction failures and incident RCA
* **Customer role.** `check_transaction(TXN-…)` traces a reference through every log and returns its outcome (success, failed and not debited, failed but debited, pending with reversal started, debited twice and reversed) and the linked incident. `check_service_status(service, time)` answers from the detected incident windows. The agent then searches for the incident's customer article in code. Internal documents (`data/ops-kb/`) are filtered out of retrieval.
* **Engineer role.** `analyze_incident(incident_id or time)` returns the root cause, confidence, competing hypotheses with evidence, timeline and impact; `search_logs` greps the raw logs. Log lines are PII-masked before they reach the model. The agent then retrieves the matching runbook and postmortem.
* **Regenerate.** `python -m helpdesk.incidents.generate` then `python -m helpdesk.incidents.kb` (needs `requirements-dev.txt`). Evaluate with `python -m eval.run_incidents`.

## API routes
| Route | Purpose |
|---|---|
| `POST /api/auth/login`, `GET /api/auth/me` | sign in to one portal (customer / engineer / admin), check the token |
| `GET /api/customer/accounts` | signed-in customer: masked accounts and own recent transactions |
| `GET /api/demo-customers` | admin: demo customers to chat as |
| `GET /api/status` | model, embedder, library size, guard settings, cache stats |
| `POST /api/chat` / `POST /api/chat/stream` | ask a question (JSON / live events) |
| `GET /guide/{id}` / `GET /api/guide/{id}` | source PDF / parsed guide |
| `POST /api/retrieval/explain` | per-stage rankings for the Retrieval lab |
| `POST /api/safety/check` | run the guard rails on any text |
| `GET /api/traces`, `GET /api/traces/{id}` | trace dashboard |
| `GET /api/tickets`, `POST /api/tickets/{id}/approve\|reject` | human-in-the-loop queue |
| `GET /api/eval/{agent\|baseline\|retrieval\|agent_faults\|redteam\|incidents\|portal}` | evaluation results (admin) |
| `GET /api/incidents`, `GET /api/incidents/{id}` | incident list; full RCA (root cause, hypotheses, timeline, heatmap, chains, documents) |
| `GET /api/incidents/{id}/logs?source&q&level&limit` | raw log lines with a regex filter |
| `GET /api/transactions/{ref}` | one transaction traced across all logs, with outcome and linked incident |
