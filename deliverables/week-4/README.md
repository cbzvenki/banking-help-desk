# Week 4: evaluation, observability and shipping

**Brief sections V and VI.**

| File | What it is |
|---|---|
| `05_evaluation_report.md` | Generated report: metrics, per-category accuracy, failure taxonomy, failed queries |
| `traces_summary.md`, `traces_export.json` | Export of recent OpenTelemetry traces (the live dashboard is the app's Traces page) |
| `06_responsible_ai.md` | Direct and corpus prompt injection, PII redaction, refusals, human-in-the-loop approvals |
| `redteam_results.json` | 27 red-team tests in 4 suites |

## Deployment (section VI)
| Requirement | Where |
|---|---|
| React front end | `frontend/` (pre-built in `frontend/dist`) |
| API | `helpdesk/server.py` (FastAPI) |
| Containerised | `Dockerfile`, `docker-compose.yml` (app + Jaeger at http://localhost:16686) |
| Rate limiting | token bucket in `helpdesk/server.py`, plus the endpoint client's one-request queue and 55 req/min pacing in `helpdesk/llm.py` |
| Caching | TTL answer cache in `helpdesk/server.py`, embeddings disk cache in `helpdesk/retrieval.py` |
| Tracing | `helpdesk/tracing.py`: SQLite span store for the dashboard, optional OTLP export to Jaeger or Langfuse |

Reproduce: `python -m eval.redteam`, `python -m eval.make_report`, or everything with `python -m eval.run_all`.

## Gate checklist
- [x] Accuracy, task completion, tool calls, cost and latency per query
- [x] Failure taxonomy: retrieval miss, reasoning error, tool-call error, hallucination
- [x] Tracing with a dashboard
- [x] React UI, Docker, rate limiting, caching
- [x] Red team covering injection in the corpus, PII, refusals and human-in-the-loop
- [ ] Docker image built and run on your machine (`docker compose up --build`)
