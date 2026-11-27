# 4. Agentic layer (Week 3)

Hand-rolled in `helpdesk/agent.py` rather than LangGraph or CrewAI, so that every guard rail is explicit, unit-tested and visible in traces. The pattern is an explicit **planner → executor → critic** loop.

```
question ─► GUARD ─► PLANNER ─► EXECUTOR ─► WRITER ─► CRITIC ─► answer
             │  (JSON plan)   (tools)    (JSON draft)  │ revise ≤2 (re-search missing parts)
             └─► refusal                                └─► extractive fallback if still failing
```

| Stage | Model call? | Responsibility |
|---|---|---|
| Guard | no | PII redaction; injection, harmful, private-data and off-topic screen; follow-up detection |
| Planner | yes (`Plan` schema) | intent (answer, refuse, escalate, clarify), up to 4 sub-questions, up to 6 tool steps |
| Executor | no | runs tools, reads the top guides per search, records evidence and tool output |
| Writer | yes (`Answer` schema) | numbered steps with `[n]` citations, using only evidence and tool output |
| Critic | yes (`Critique` schema) plus code checks | citations valid, grounding ≥ 60%, numbers match tools, handover mentioned, safety checks, all parts covered |

## Tools (`helpdesk/tools.py`)

| Tool | Purpose | Validation |
|---|---|---|
| `search_guides(query, topic?, k?)` | hybrid search + rerank | non-empty query, k 1–6, retry without topic on error |
| `read_guide(guide_id)` | full guide, sanitised | id must exist; helpful error lists the format |
| `browse_topic(topic)` | list guides in a topic | fuzzy topic match |
| `emi_calculator(principal, annual_rate, months)` | loan EMI and interest | amounts like "5,00,000" or "20 lakh", ranges checked |
| `deposit_calculator(principal, annual_rate, months, compounding)` | FD maturity | ranges checked |
| `check_service_status(service, time?, date?)` | is a service disrupted now (the real time, or `DEMO_NOW`) or at the time and day the customer names, from the incidents detected in the logs; no named time means right now, and past incidents are not mentioned | known services; times like 15:40, 3:40 pm, now; days like 20 Nov, yesterday, 2026-11-20 (read from the customer's own words) |
| `check_transaction(reference)` | traces a `TXN-…` reference across all logs: outcome, whether money left the account, linked incident | reference format checked |
| `analyze_incident(incident_id?, time?)` | **engineer only**: root cause, confidence, competing hypotheses with evidence, timeline, impact | INC-01…INC-10 or a time |
| `search_logs(query, incident_id?, source?, limit?)` | **engineer only**: regex search of the raw logs, PII-masked | valid regex, known source |
| `connect_to_agent(reason, summary)` | **consequential**, hands the chat to a human support agent (with any matched incident) | only for action requests or when no guide answers |

Engineer-only tools are refused by the toolbox itself when the role is `customer`, so the planner cannot reach them even if it tries. After a transaction or status check links to an incident, the executor searches for that incident's customer article; after `analyze_incident` it searches for the runbook and postmortem (see `09_incident_rca.md`).

Every tool runs in a thread pool with a timeout (`TOOL_TIMEOUT`, 8 s). Bad arguments raise `ToolError`, which is recorded, shown in the trace, and doesn't crash the run.

## Persistent state (`helpdesk/memory.py`)
SQLite tables `turns`, `handoffs` and `handoff_messages`. The planner gets the last 3 turns. A short follow-up ("what if…", "and how…", or a bare pronoun) is merged with the previous question for retrieval, and guides already shown in the previous turn are skipped so the follow-up gets new information. State survives restarts.

## Error handling required by the brief

| Failure | Handling |
|---|---|
| Tool failure or timeout | `ToolError` captured, `tool_error` event, retry where meaningful, the run continues |
| Malformed JSON | constrained decoding → tolerant extraction and repair → pydantic validation → up to 2 retries with the validation error → planner fallback (single search) or writer fallback (extractive answer) |
| Hallucinated tool name | rejected by the `Step` schema validator and retried with the valid tool list |
| Infinite loops | duplicate (tool, args) calls are skipped (`loop_prevented`); critic revisions capped at 2 |
| Step cap | `AGENT_MAX_STEPS=10` (the capstone cap; the writer and critic always keep 2 of them) (planner + each tool + writer + critic each count) |
| Token budget | `AGENT_TOKEN_BUDGET=12000` per query, checked before every step |
| Endpoint limits | one request at a time per key (semaphore), 55 requests/min pacing, 429/5xx retried after 2, 4 and 8 s, max_tokens capped at 1024 |

The fault-injection run (`python -m eval.run_agent --fault-rate 0.3 --name agent_faults`) corrupts 30% of model outputs to show these paths working. See the *Reliability under malformed JSON* card.
