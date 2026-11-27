# Scope extension: transaction failures across Netbanking and Mobile Banking

**Goal.** A customer whose payment failed comes to the same help desk chat. The help desk tells them what happened to their money and what to do. A support engineer using the same chat gets the root cause, with evidence, from the logs of two apps that share one platform.

**Setting.** Netbanking (Java / Spring Boot, multi-line logs) and Mobile Banking (Node.js, JSON logs) share a Kubernetes cluster, an ingress gateway, a NAT gateway, PostgreSQL and Redis.

## What was delivered

| Item | Where |
|---|---|
| Design, scenarios, evaluation and how to reproduce | `09_incident_rca.md` (this folder) |
| 10 failure scenarios, 7 log files each (~27,000 events) | `data/ops-logs/INC-01 … INC-10/` |
| 13 customer articles, 10 runbooks, 10 postmortems, 3 platform references (36 PDFs) | `data/guides/21-txn-failures/`, `data/ops-kb/` · index: `knowledge_documents_index.json` |
| Log parsers, RCA engine, transaction tracing | `helpdesk/incidents/` |
| 3 new agent tools + time-aware status tool, customer / engineer roles | `helpdesk/tools.py`, `helpdesk/agent.py` |
| Incident RCA page, role switch and transaction starters in the chat | `frontend/src/pages/Incidents.jsx`, `frontend/src/pages/Assistant.jsx` |
| Second gold set (57 queries) | `eval_set_incidents.jsonl` |
| Results: RCA on 50 incidents, 140 transactions, 57 agent queries | `incidents_results.json` |
| Tests | `tests/test_incidents.py` (17 tests) |
| Screenshots | `../final/screenshots/incident-*.png`, `chat-transaction.png`, `chat-engineer.png` |

## The ten scenarios

Heavy DB query · DB lock contention · Memory leak / GC / OOM · Pod crash loop · Redis eviction · NAT port exhaustion · Ingress rate limit · DB connection pool exhaustion · TLS certificate expiry · Duplicate debit from retries.

## Gate checklist
- [x] Every scenario has its own logs, customer article, runbook, postmortem and eval queries
- [x] Root cause found for all 10 shipped incidents and 40 re-generated variants (offline run)
- [x] Customers never see internal documents or engineer tools (checked on every customer query)
- [x] Week-1 gold set left frozen; the effect of the new documents on it is reported, not hidden
- [ ] Re-run `python -m eval.run_incidents` against Qwen3-8B and update the numbers

**Honest reading.** The log generator, detectors and gold set were written together, so the RCA numbers show the engine works as designed on ten known failure modes. They do not show it generalises to real production logs.
