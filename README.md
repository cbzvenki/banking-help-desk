# Banking Help Desk for India National Bank (INB)

A multi-agent customer-service help desk for retail banking, built **entirely on a hosted ≤8B model** (Qwen/Qwen3-8B) and an embeddings endpoint (bge-small-en-v1.5). It answers from 553 bank help guides with citations, uses tools, keeps conversation state, checks its own drafts, and hands consequential actions to a human.

It also handles **failed transactions**. Netbanking (Java/Spring Boot) and Mobile Banking (Node.js) share one Kubernetes cluster, ingress gateway, NAT gateway, PostgreSQL and Redis. When a payment fails, the same chat tells the customer what happened to their money, and gives a support engineer the root cause from seven correlated log formats. Ten failure scenarios ship with their logs, customer articles, runbooks and postmortems (see `docs/09_incident_rca.md`).

It is presented as the help desk of **India National Bank (INB)**, a fictional bank, with three portals on separate URLs, each with its own sign-in:

| Portal | URL | For |
|---|---|---|
| Customer website | http://127.0.0.1:8765/customer (also `/`) | Bank home page with the INB Help Desk chat. General questions without login; own accounts and transactions after login |
| Support console | http://127.0.0.1:8765/engineer | Support engineers: assistant and incident RCA, customer data masked |
| Admin dashboard | http://127.0.0.1:8765/admin | Chat with live agent reasoning, Incident RCA, Evaluation, Retrieval lab, Traces, Responsible AI, Architecture |

### Demo sign-in

| Portal | User | Password |
|---|---|---|
| Customer | `INB1001` (Priya Sharma), `INB1002` (Rahul Verma), `INB1003` (Ananya Iyer) | `Customer@123` |
| Support engineer | `eng.arjun` (Arjun Mehta), `eng.kavya` (Kavya Nair) | `Engineer@123` |
| Admin | `admin` | `Admin@123` |

These are local demo credentials; each portal accepts only its own users. Tokens are signed with `AUTH_SECRET` from `.env` (if unset, a random key is created in `.state/auth_secret`). Details, routes and boundaries: `docs/10_portals_and_access.md`.

## 1. Run it

Folder and file names are kept short so the project extracts cleanly on Windows, even inside a deep folder such as Downloads (every path inside the zip is under 100 characters). Guide titles and topic names shown in the app come from the PDFs and `helpdesk/corpus.py`, not from the file names.

### Windows
1. Extract the whole ZIP to a folder you can write to. Install Python 3.12+ from python.org if needed.
2. Double-click **Start Banking Chat.cmd**. The first run installs the libraries (internet needed) and creates `.env`.
3. The browser opens at http://127.0.0.1:8765/. Keep the launcher window open.

### macOS / Linux
```bash
./start.sh                # first run creates .venv, installs requirements, creates .env
```
or manually: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python app.py`

### Docker (app + Jaeger trace UI)
```bash
cp .env.example .env      # fill in keys first
docker compose up --build # app: http://localhost:8765   Jaeger: http://localhost:16686
```

With no keys in `.env`, the app runs in **offline simulator mode**: every screen works, and the badge shows "Offline simulator". Use this as a fallback for the demo.

## 2. Connect the course endpoints

Edit `.env` (created from `.env.example`). Keys stay in `.env` and are never committed. `.gitignore` and `.dockerignore` exclude it.

```ini
LLM_BASE_URL=https://103.42.50.41:1034/v1      # groups 046-065 (vm04). Other groups: see the comment in .env.example
LLM_MODEL=Qwen/Qwen3-8B
LLM_API_KEY=<your group API key>
LLM_CA_CERT=certs/vm04-ca.crt

EMBED_BASE_URL=https://103.42.50.41:1035/v1
EMBED_MODEL=bge-small-en-v1.5
EMBED_API_KEY=<shared embedding key>
EMBED_CA_CERT=certs/vm02-ca.crt
```

Check both endpoints with `python check_endpoints.py` (use `.venv\Scripts\python.exe` on Windows). The client follows the course limits: **one active request per key** (requests are queued), 55 requests per minute, `max_tokens` ≤ 1024, retries on 429/503 after 2, 4 and 8 s, and Qwen3 thinking mode off.

## 3. Reproduce the evaluation

```bash
python -m eval.run_all        # retrieval grid, 4 prompt baselines, agent, fault injection (offline only), red team, incident RCA, customer portal, reports, deliverables/
python -m eval.run_incidents  # only the transaction-failure / incident-RCA evaluation (57 queries + 50 incidents)
python -m eval.run_agent --judge   # optional: add LLM-as-judge scores (endpoint only)
python -m eval.run_portal     # only the customer-portal evaluation (greetings, standard questions, login and engineer boundaries)
python -m pytest -q tests     # 71 unit tests
```
**Reports update automatically.** `eval.run_all` ends by rebuilding `docs/05_evaluation_report.md` and everything in `deliverables/` with the new numbers, including `deliverables/final/technical_report.pdf/.docx` and `deliverables/final/evaluation_report.pdf/.docx`. Nothing extra needs installing: the Word files are made by the pandoc that ships inside the `pypandoc_binary` package (in `requirements.txt`), and on Windows the PDFs are saved by **Microsoft Word** itself (through `pywin32`), so the PDF matches the Word file. Without Word, LibreOffice is used if present, else a pure-Python renderer (`pip install -r requirements-dev.txt`). To rebuild only the reports from existing results: `python -m eval.package_deliverables` (under a minute, no model calls).

Results go to `eval/results/*.json`, appear in the UI, and are written to `docs/05_evaluation_report.md`. With the endpoint, a full run makes about 400 model calls one at a time, so allow 30–60 minutes.

> The shipped results were produced in **offline-simulator mode**. Retrieval numbers are real. Agent and baseline numbers validate the harness. Re-run with the endpoint before writing the report.

### Deliverables
- **Git repository with the full agent stack:** this folder is a git repository (`git log` shows the history). To publish it, create an empty repository on GitHub, then run `git remote add origin <url>` and `git push -u origin main`. `.env`, `.state/` and `node_modules/` are ignored, so no keys or local state are committed.
- **Trace dashboard with real query executions:** Admin → **Traces**. Every query is recorded as an OpenTelemetry trace in `.state/traces.db`. A fresh install loads the 60 executions recorded during the last evaluation run (`deliverables/week-4/traces_export.json`), and every new question is added live. Optional Jaeger view: `docker compose up`, then http://localhost:16686.
- **Evaluation report with the failure taxonomy:** `deliverables/final/evaluation_report.pdf` / `.docx` / `.md` (also `docs/05_evaluation_report.md`), regenerated by `python -m eval.run_all`.
- **12-page technical report:** `deliverables/final/technical_report.pdf` / `.docx`.

## 4. Where each part lives

| Part | Where |
|---|---|
| Task specification and gold queries | `docs/01_task_specification.md`, `eval/eval_set.jsonl` (88 queries, 9 categories) |
| Prompting strategies and how the model breaks | `eval/run_baseline.py`, `docs/02_prompt_baseline.md` |
| Corpus, chunking experiments, hybrid retrieval, reranker, citations | `helpdesk/retrieval.py`, `eval/run_retrieval.py`, `docs/03_retrieval.md` |
| Planner → executor → critic, tools, memory, error handling | `helpdesk/agent.py`, `helpdesk/tools.py`, `helpdesk/memory.py`, `helpdesk/llm.py`, `docs/04_agent_design.md` |
| Evaluation and tracing | `eval/run_agent.py`, `eval/common.py`, `helpdesk/tracing.py`, Traces page |
| UI, deployment, safety | `frontend/`, `Dockerfile`, `docker-compose.yml`, `helpdesk/server.py`, `eval/redteam.py`, `docs/06_responsible_ai.md` |
| Transaction failures across Netbanking and Mobile Banking | `helpdesk/incidents/`, Incident RCA page, `eval/run_incidents.py`, `docs/09_incident_rca.md` |
| Report and demo | `deliverables/final/technical_report.docx`, `docs/08_demo_script.md` |

The course requirements are mapped one by one on the app's **Architecture** page.

**Week-by-week deliverables** are collected in `deliverables/` (one folder per week, `extension-incident-rca/`, `extension-portals/` and `final/`). Start at `deliverables/INDEX.md`.

## 5. Project layout
```
app.py                  entry point (FastAPI + uvicorn)
helpdesk/                agent, retrieval, tools, safety, memory, tracing, LLM client, offline simulator
helpdesk/incidents/      transaction-failure extension: scenarios, log generator, parsers, RCA engine, knowledge PDFs
eval/                   eval set, evaluation scripts, results/
frontend/               React + Vite source; dist/ is pre-built, so Node is not needed to run
data/guides/            524 customer help PDFs in 21 topics (topic 21: transaction failures and outages)
data/ops-kb/            23 internal runbooks, postmortems and platform references (never shown to customers)
data/ops-logs/INC-xx/    seven log files per incident (regenerate: python -m helpdesk.incidents.generate, then .kb)
certs/                  course CA certificates (public certificates, not secrets)
docs/                   specification, design, evaluation, responsible AI, report template, demo script
deliverables/           week-1 … week-4, extensions and final/ (technical report .docx/.pdf, screenshots), INDEX.md
tests/                  unit tests
```

To change the UI: `cd frontend && npm install && npm run dev` (proxies to the Python server on 8765), then `npm run build`.

Read **Backend walkthrough.md** for a guided tour of the code.
