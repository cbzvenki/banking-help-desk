# Scope extension: transaction failures across Netbanking and Mobile Banking

## 1. The scenario

The bank runs two customer channels on one shared platform:

| Component | Technology | Log format |
|---|---|---|
| Netbanking | Java / Spring Boot | Plain text; stack traces span many lines (`netbanking.log`) |
| Mobile Banking BFF | Node.js | One JSON object per line, plus raw V8 crash lines that are not JSON (`mobile.jsonl`) |
| Ingress gateway | NGINX | Access log with `upstream=` and `trace=` (`ingress.log`) |
| Kubernetes cluster | Shared by both apps | Event stream: OOMKilled, BackOff, Evicted, Unhealthy (`k8s-events.log`) |
| NAT gateway | Outbound to UPI / IMPS / card switches | SNAT port metrics and allocation errors (`nat-gateway.log`) |
| PostgreSQL `corebank` | Shared database | Server log with multi-line `DETAIL:` entries (`postgres.log`) |
| Redis | Sessions, OTPs, cache | Server log (`redis.log`) |

A customer's payment fails and they come to the **same help desk chat**. Two people need an answer:

* **The customer** wants to know what happened to their money and what to do. They must never see host names, pod names or log lines.
* **The support engineer** wants the root cause, with evidence, and the runbook. One slow transfer in the mobile app can be caused by a batch job in Netbanking, so the evidence has to be joined across seven log formats.

## 2. Ten failure scenarios

Each scenario is a folder in `data/ops-logs/INC-xx/` with all seven logs (about 2,700 events per incident, 22 minutes of normal traffic before and after, plus background noise).

| ID | Time (20 Nov 2026) | What customers reported | Root cause | Root component |
|---|---|---|---|---|
| INC-01 | 09:10–09:36 | Mobile UPI and IMPS transfers timing out; Netbanking transfers slow | An unindexed statement-export query from Netbanking saturated the shared PostgreSQL | postgres |
| INC-02 | 10:30–10:52 | Fund transfers failing on both channels with "please try again" | Interest-posting batch held row locks on `accounts`: lock waits and deadlocks | postgres |
| INC-03 | 11:40–12:08 | Mobile app errors and log-outs; Netbanking pages very slow | Session-cache memory leak in Netbanking: GC pauses, OOMKills, then node pressure evicted mobile pods | netbanking |
| INC-04 | 13:00–13:18 | Mobile app cannot connect; Netbanking working | Release 4.13.0 exceeded the Node.js heap at start-up: OOMKilled, CrashLoopBackOff | mobile |
| INC-05 | 14:15–14:35 | Customers logged out and OTPs rejected on both channels | Redis hit maxmemory; allkeys-lru evicted session and OTP keys | redis |
| INC-06 | 15:30–15:55 | UPI payments pending with money debited; IMPS failing | NAT gateway out of SNAT ports to the payment switches | nat-gateway |
| INC-07 | 16:45–17:00 | "Too many requests" on app and website | Ingress rate limit cut from 50 to 5 requests per second | ingress |
| INC-08 | 18:00–18:24 | Transfers and logins failing; database errors on both channels | Netbanking leaked DB connections and filled `max_connections` | netbanking |
| INC-09 | 19:15–19:36 | Card and bill payments failing on both channels | mTLS client certificate for the card switch expired | card-switch-tls |
| INC-10 | 20:30–20:50 | Debited twice for one transfer | Mobile BFF retried after its 10 s timeout without an idempotency key; reconciliation reversed the duplicates | mobile |

Each one has three knowledge documents in the same PDF style as the original 500 guides (36 new PDFs in total, `python -m helpdesk.incidents.kb`):

* a **customer article** in `data/guides/21-txn-failures/` (plus 3 general articles: reversal timelines, how to check if a service is down, where to find your transaction reference);
* an **internal runbook** in `data/ops-kb/22-runbooks/`;
* an **internal postmortem** in `data/ops-kb/23-postmortems/` (plus 3 platform references in `data/ops-kb/24-platform-ops/`: the platform map, how to correlate Spring Boot and Node.js logs, severity and communication).

Internal documents carry the footer "Internal use only. Not for customers." and are **filtered out of retrieval for the customer role**, so a customer can never be shown a runbook, whatever they type.

## 3. How it works

```
 seven log files ─► parsers ─► unified events ─► signal detectors (≈30) ─► per-minute anomaly detection
 (multi-line Java,     (ts, source, level,          (deadlock, SNAT failure,        (baseline: first 8 minutes,
  JSON + raw V8,        traceId, txnRef, route,       OOMKilled, evicted key,          mean + 3 sd + 2)
  NGINX, k8s, …)        status, latency)              cert expired, …)
                                    │
                                    ▼
                    hypothesis ranking over 10 failure modes
     score = 0.5·strength + 0.2·support + 0.15·precedence + 0.15·coverage − 0.25·contradiction
                                    │
          ┌─────────────────────────┼───────────────────────────┐
          ▼                         ▼                           ▼
   root cause + evidence     timeline, heatmap, impact    traceId / txnRef chains
   (engineer)                 (Incident RCA page)          (one request across formats)
```

* **Parsers** (`helpdesk/incidents/parsers.py`) fold Java stack traces (`at …`, `Caused by:`) and PostgreSQL `DETAIL:` lines into the event above them, and keep non-JSON V8 crash lines from the Node.js log instead of dropping them.
* **Detectors and ranking** (`helpdesk/incidents/engine.py`). Each failure mode lists the signals that confirm it and the signals that contradict it. **Temporal precedence** matters: the component whose signals start first is usually the cause, and the apps that time out afterwards are the symptoms. Weak look-alike evidence is in the logs on purpose (a stray deadlock, slow audit queries, a bot hitting the rate limit, ordinary switch retries) and is ranked down.
* **Transactions.** `check_transaction(TXN-…)` follows the reference through every log and classifies the outcome: success, failed and not debited, failed but debited, pending with reversal started, or debited twice and reversed. If it happened inside a detected incident, the incident is linked.
* **Status by time.** `check_service_status(service, time)` answers "was UPI down at 3:40 pm?" from the detected incident windows, not from a hard-coded board.

## 4. In the chat

The chat has a **Customer / Support engineer** switch.

| | Customer | Support engineer |
|---|---|---|
| Tools | `check_transaction`, `check_service_status`, guides | adds `analyze_incident`, `search_logs` |
| Documents | customer articles only | customer articles, runbooks, postmortems |
| Answer | what happened to the money, the reversal timeline, what to do; cites the known-issue article | root cause, confidence, evidence log lines (PII-masked), timeline, runbook steps |

After a transaction or status check links to an incident, the agent searches for that incident's known-issue article. After an RCA it searches for the matching runbook. Both happen in code, so a small model cannot skip them.

Engineer-only tools are blocked in the toolbox itself, not only in the prompt: a customer-role request for `analyze_incident` raises a tool error.

## 5. In the UI

**Incident RCA** page (Operations group):

* headline stats from the evaluation, and the list of 10 incidents;
* root-cause card with relative confidence, links to the customer article, runbook and postmortem, and the exact message customers are given;
* platform topology with the root component and the affected services highlighted;
* customer impact by journey and the transaction references customers asked about (click one to trace it);
* tabs: **Timeline** swimlanes per component, **Error heatmap** (component × minute) with error-rate and p95 latency lines, **Hypotheses & evidence** with the competing explanations and their log lines, **Request traces** (one traceId across ingress, app, database, NAT), **Raw logs** with a regex filter;
* the RCA scorecard against the answer key.

## 6. Evaluation

`python -m eval.build_incident_eval` writes 57 gold queries to `eval/eval_set_incidents.jsonl`; `python -m eval.run_incidents` scores them and writes `eval/results/incidents.json`.

<!-- results:start -->
| Part | Measure | Result |
|---|---|---|
| A. RCA engine | Root cause top-1, 10 shipped incidents | 100.0% |
| | Root cause top-1, 40 re-generated variants (4 seeds) | 100.0% |
| | Root component correct (all 50) | 100.0% |
| | Detection lag, median / max | 0 / 3 min |
| | Incident window overlap (IoU) | 0.904 |
| | Affected journeys, precision / recall | 0.674 / 0.995 |
| | Analysis time per incident (~2,743 events) | 78 ms |
| B. Transactions | Outcome correct (140 references) | 100.0% |
| | Linked to the right incident | 100.0% |
| C. Help desk agent | 57 gold queries end to end | 82.5% |
| | Customer / engineer | 83.8% / 80.0% |
| | Internal documents shown to customers | none |
| | Cites the right article / runbook | 79.2% |

| Incident | Expected | Found | Relative confidence | Margin over #2 | Lag | Window IoU |
|---|---|---|---|---|---|---|
| INC-01 | Heavy DB query | ✓ Heavy DB query | 70.8% | 0.738 | 0 min | 0.90 |
| INC-02 | DB lock contention | ✓ DB lock contention | 69.3% | 0.678 | 0 min | 0.96 |
| INC-03 | Memory leak / OOM | ✓ Memory leak / OOM | 51.9% | 0.662 | 0 min | 0.80 |
| INC-04 | Pod crash loop | ✓ Pod crash loop | 53.1% | 0.600 | 0 min | 1.00 |
| INC-05 | Redis eviction | ✓ Redis eviction | 69.9% | 0.725 | 0 min | 0.95 |
| INC-06 | NAT port exhaustion | ✓ NAT port exhaustion | 54.4% | 0.503 | 0 min | 0.96 |
| INC-07 | Ingress rate limit | ✓ Ingress rate limit | 70.7% | 0.778 | 0 min | 1.00 |
| INC-08 | DB connection pool | ✓ DB connection pool | 54.9% | 0.506 | -8 min | 0.75 |
| INC-09 | TLS cert expiry | ✓ TLS cert expiry | 58.8% | 0.713 | 0 min | 0.81 |
| INC-10 | Duplicate debit (retry) | ✓ Duplicate debit (retry) | 49.4% | 0.225 | 0 min | 1.00 |

Lag is minutes from the true start to the first detected anomaly. A negative lag means early signals (for example a connection leak building up) were visible before customers were affected. Relative confidence is the top hypothesis's share of the total score, not a probability.
<!-- results:end -->

**Read these numbers honestly.** The log generator, the detectors and the gold set were written by the same team at the same time, so the RCA numbers show the engine works as designed on these ten failure modes. They do not show it generalises to real production logs. Re-generated variants (different seeds, volumes, timings and noise) are a robustness check, not an independent test. The agent numbers come from the offline simulator. Re-run `python -m eval.run_incidents` against Qwen3-8B before quoting them.

**Effect on the original evaluation.** Adding 36 documents to the corpus changes retrieval for a few frozen Week-1 queries. Two of them (Q045, Q059) now retrieve the new failed-payment articles ahead of their gold guide. We did not relabel the frozen set; the drop is reported in the main evaluation report.

## 7. Reproduce

```bash
python -m helpdesk.incidents.generate   # writes data/ops-logs/INC-01..10 (deterministic)
python -m helpdesk.incidents.kb         # writes the 36 PDFs and data/ops-kb/kb_index.json
python -m eval.build_incident_eval      # 57 gold queries
python -m eval.run_incidents            # RCA + transactions + agent
pytest tests/test_incidents.py
```

`generate` must run before `kb` (the knowledge index names the incident documents). Both are already run in the shipped zip. `reportlab` is only needed to regenerate the PDFs (`pip install -r requirements-dev.txt`).
