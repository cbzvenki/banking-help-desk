"""The ten transaction-failure scenarios on the shared platform, and the knowledge documents written for them.

Platform (one public cloud, one Kubernetes cluster):

    customers ──> Ingress gateway ──> Netbanking (Java / Spring Boot, multi-line text logs)
                                  └─> Mobile Banking BFF (Node.js, JSON logs)
    both apps ──> PostgreSQL "corebank" (shared)   ──> Redis (sessions, OTPs, cache, shared)
    both apps ──> NAT gateway ──> UPI switch (NPCI), IMPS switch, card switch (mTLS)

Each scenario below is used three ways:
  * `generate.py` writes its seven log files (what really happened, from each component's point of view)
  * `kb.py` writes its customer article, runbook and postmortem into the RAG library
  * `eval/run_incidents.py` checks the RCA engine against `truth` (the engine itself never reads `truth`)

`reported` is what the help desk / alerting knew at the time: a symptom, never the cause.
"""

DEMO_DAY = "2026-11-20"
DEMO_NOW = "2026-11-20T15:42"   # "now" for live service status in the demo (INC-06 is ongoing)

SCENARIOS = [
    {
        "id": "INC-01", "start": "09:10", "minutes": 26, "seed": 101,
        "reported": "Mobile UPI and IMPS transfers timing out; Netbanking transfers slow",
        "channels": ["mobile", "netbanking"], "journeys": ["UPI", "IMPS", "NEFT"],
        "truth": {"root_service": "postgres", "category": "heavy_db_query", "origin": "netbanking",
                  "summary": "An unindexed statement-export query from Netbanking scanned txn_history, saturating the shared PostgreSQL and starving Mobile Banking transfers."},
        "customer": {
            "title": "Transfer timed out or is slow during a service disruption",
            "steps": ["Check the transaction status in your history before retrying; a timed-out transfer may still complete or be reversed automatically.",
                      "If money was debited but the transfer failed, wait for the automatic reversal, usually within 1 working day, before raising a complaint."],
            "next": "Raise a complaint with the transaction reference if the amount is not credited back within 5 working days.",
        },
        "runbook": {
            "title": "Runbook: shared PostgreSQL saturated by a heavy query",
            "steps": ["Confirm in postgres.log: 'duration:' entries above 10 s and temporary files from one application; list them with pg_stat_activity ordered by query_start.",
                      "Terminate the offending backend with pg_terminate_backend, disable the feature that issued it (statement export flag), and watch transfer latency recover."],
            "next": "Add the missing index on txn_history(account_id, posted_at) and move large exports to the read replica.",
        },
        "postmortem": {
            "title": "Postmortem INC-01: statement export query starved Mobile Banking",
            "steps": ["Timeline: a Netbanking statement export ran a full scan on txn_history; PostgreSQL CPU and I/O saturated and transfer queries from both apps exceeded the 30 s timeout.",
                      "Root cause: a missing composite index plus exports running on the primary database shared by both apps; Mobile Banking had no isolation from Netbanking load."],
            "next": "Actions: index added, exports moved to the replica, per-application statement_timeout and connection quotas introduced.",
        },
    },
    {
        "id": "INC-02", "start": "10:30", "minutes": 22, "seed": 202,
        "reported": "Fund transfers failing on both channels with 'please try again'",
        "channels": ["mobile", "netbanking"], "journeys": ["IMPS", "NEFT", "UPI"],
        "truth": {"root_service": "postgres", "category": "db_lock_contention", "origin": "netbanking",
                  "summary": "The Netbanking interest-posting batch job held row locks on the accounts table during business hours, causing lock waits and deadlocks for transfers from both apps."},
        "customer": {
            "title": "Transfer failed with 'please try again later'",
            "steps": ["Wait a few minutes and check your transaction history; failed transfers during this kind of disruption do not debit your account.",
                      "Retry the transfer once the app shows it as failed; do not retry while it is still processing, to avoid a double payment."],
            "next": "If the amount was debited and the transfer still shows failed, raise a complaint with the transaction reference.",
        },
        "runbook": {
            "title": "Runbook: lock contention and deadlocks on the accounts table",
            "steps": ["Confirm 'still waiting for ShareLock' and 'deadlock detected' in postgres.log and find the blocking process with pg_blocking_pids; check whether a batch job is running.",
                      "Pause the batch job, let blocked transactions drain, and resume it only in the off-peak window with smaller commit batches."],
            "next": "Check that batch jobs use SKIP LOCKED or chunked commits and run outside business hours.",
        },
        "postmortem": {
            "title": "Postmortem INC-02: interest batch locked accounts during business hours",
            "steps": ["Timeline: the interest-posting job started at 10:30 instead of 02:00 after a scheduler change and updated accounts in one long transaction.",
                      "Root cause: one long transaction holding row locks; transfers from both channels waited, hit deadlocks and failed."],
            "next": "Actions: scheduler guard for business hours, 5,000-row commit batches, lock_timeout of 3 s for online transfers.",
        },
    },
    {
        "id": "INC-03", "start": "11:40", "minutes": 28, "seed": 303,
        "reported": "Mobile app errors and log-outs; Netbanking pages very slow",
        "channels": ["netbanking", "mobile"], "journeys": ["Login", "UPI", "IMPS", "NEFT"],
        "truth": {"root_service": "netbanking", "category": "memory_leak", "origin": "netbanking",
                  "summary": "A session-cache memory leak in Netbanking caused long GC pauses and OOMKills; node memory pressure then evicted Mobile Banking pods on the same nodes."},
        "customer": {
            "title": "App shows errors or logs you out repeatedly",
            "steps": ["Close and reopen the app, then log in again; your money and pending payments are not affected by a log-out.",
                      "Check the transaction history before repeating any payment you started just before the error."],
            "next": "If the problem continues for more than an hour, use the other channel (Netbanking or the app) or contact support.",
        },
        "runbook": {
            "title": "Runbook: Netbanking memory leak and node memory pressure",
            "steps": ["Confirm rising heapUsed and long 'GC pause' warnings in netbanking.log, then OOMKilled and Evicted events in k8s-events.log.",
                      "Restart Netbanking pods in a rolling way, cordon nodes under memory pressure, and reschedule evicted Mobile Banking pods."],
            "next": "Take a heap dump before the restart, and set memory requests equal to limits so one app cannot evict another.",
        },
        "postmortem": {
            "title": "Postmortem INC-03: Netbanking memory leak evicted Mobile Banking pods",
            "steps": ["Timeline: Netbanking heap grew after a release; GC pauses passed 3 s, pods were OOMKilled and nodes hit memory pressure.",
                      "Root cause: a session attribute cache without eviction in Netbanking; Kubernetes evicted Mobile Banking pods because their requests were below their limits."],
            "next": "Actions: cache bounded, Guaranteed QoS for both apps, separate node pools for Netbanking and Mobile Banking.",
        },
    },
    {
        "id": "INC-04", "start": "13:00", "minutes": 18, "seed": 404,
        "reported": "Mobile app cannot connect; Netbanking working",
        "channels": ["mobile"], "journeys": ["Login", "UPI", "IMPS", "Card payment"],
        "truth": {"root_service": "mobile", "category": "pod_crashloop", "origin": "mobile",
                  "summary": "Mobile Banking release 4.13.0 exceeded the Node.js heap limit at start-up; pods were OOMKilled and stuck in CrashLoopBackOff until rolled back."},
        "customer": {
            "title": "Mobile app cannot connect but Netbanking works",
            "steps": ["Use Netbanking in a browser for urgent payments while the app is unavailable.",
                      "Do not reinstall the app or reset your login; the problem is on the bank's side and needs no action from you."],
            "next": "Check the app again later; payments started before the outage show their final status in the transaction history.",
        },
        "runbook": {
            "title": "Runbook: Mobile Banking pods in CrashLoopBackOff after a release",
            "steps": ["Confirm a recent Rollout event, 'JavaScript heap out of memory' lines in mobile.jsonl, and OOMKilled / BackOff events for mobile-bff.",
                      "Roll back the deployment with kubectl rollout undo and confirm new pods pass readiness before closing the incident."],
            "next": "Add a canary step and a start-up memory test to the release pipeline.",
        },
        "postmortem": {
            "title": "Postmortem INC-04: release 4.13.0 crash-looped the Mobile Banking BFF",
            "steps": ["Timeline: 4.13.0 rolled out at 13:00; every new pod loaded the full product catalogue into memory and hit the 512 MB heap limit.",
                      "Root cause: an unbounded in-memory catalogue cache and a release without canary; Netbanking was unaffected."],
            "next": "Actions: rollback, cache moved to Redis with TTL, canary at 10% with automatic rollback on restarts.",
        },
    },
    {
        "id": "INC-05", "start": "14:15", "minutes": 20, "seed": 505,
        "reported": "Customers logged out and OTPs rejected on both channels",
        "channels": ["mobile", "netbanking"], "journeys": ["Login", "OTP"],
        "truth": {"root_service": "redis", "category": "cache_eviction", "origin": "netbanking",
                  "summary": "Redis reached maxmemory after Netbanking began caching statement PDFs; allkeys-lru evicted session and OTP keys used by both apps."},
        "customer": {
            "title": "OTP rejected or you were logged out unexpectedly",
            "steps": ["Request a new OTP and use it within its validity time; older OTPs may have been cleared during the disruption.",
                      "Log in again if you were logged out; no transaction is completed without a valid OTP, so no money left your account."],
            "next": "Never share an OTP with anyone who calls you about this disruption; the bank will not ask for it.",
        },
        "runbook": {
            "title": "Runbook: Redis maxmemory and key eviction",
            "steps": ["Confirm 'evicted_keys' rising and used_memory at maxmemory in redis.log, plus 'session not found' and 'OTP not found' errors in both apps.",
                      "Flush the non-critical cache prefix (stmtcache:*), raise maxmemory temporarily, and move sessions and OTPs to a volatile-lru instance."],
            "next": "Keep sessions and OTPs in a dedicated Redis with noeviction, separate from general caching.",
        },
        "postmortem": {
            "title": "Postmortem INC-05: statement cache filled Redis and evicted OTPs",
            "steps": ["Timeline: a Netbanking change cached statement PDFs (1-2 MB each) in the shared Redis; memory reached 4 GB and allkeys-lru evicted sessions and OTPs.",
                      "Root cause: large values in a shared cache with an eviction policy unsuitable for sessions and OTPs."],
            "next": "Actions: PDFs moved to object storage, separate Redis for sessions and OTPs, alert at 80% of maxmemory.",
        },
    },
    {
        "id": "INC-06", "start": "15:30", "minutes": 25, "seed": 606,
        "reported": "UPI payments pending with money debited; IMPS failing",
        "channels": ["mobile", "netbanking"], "journeys": ["UPI", "IMPS"],
        "truth": {"root_service": "nat-gateway", "category": "nat_port_exhaustion", "origin": "nat-gateway",
                  "summary": "The NAT gateway ran out of SNAT ports for connections to the UPI and IMPS switches, so outbound payment calls timed out after the debit was posted."},
        "customer": {
            "title": "UPI payment pending or failed but money debited",
            "steps": ["Do not pay again yet; a pending UPI payment either completes or is reversed automatically.",
                      "Check the status with the transaction reference; reversals of failed UPI payments are usually credited within 1 working day (T+1)."],
            "next": "If the amount is not back within 5 working days, raise a complaint with the reference; compensation rules apply for late reversals.",
        },
        "runbook": {
            "title": "Runbook: NAT gateway SNAT port exhaustion to payment switches",
            "steps": ["Confirm 'SNAT port allocation failed' in nat-gateway.log and connect timeouts to upi-switch / imps-switch in both apps while the database is healthy.",
                      "Add public IPs to the NAT gateway, enable connection reuse (keep-alive) in the switch clients, and reconcile debited-but-pending payments."],
            "next": "Alert on SNAT ports above 80% and run the reversal job for every debited transaction without a switch response.",
        },
        "postmortem": {
            "title": "Postmortem INC-06: NAT port exhaustion delayed UPI and IMPS",
            "steps": ["Timeline: the salary-day peak opened a new TCP connection per payment; the single NAT IP ran out of 64,512 SNAT ports at 15:30.",
                      "Root cause: no connection pooling in the switch clients and one NAT IP for all outbound payment traffic."],
            "next": "Actions: 4 NAT IPs, HTTP keep-alive pools, automatic reversal of pending debits after 30 minutes.",
        },
    },
    {
        "id": "INC-07", "start": "16:45", "minutes": 15, "seed": 707,
        "reported": "Many requests rejected with 'too many requests' on app and website",
        "channels": ["mobile", "netbanking"], "journeys": ["Login", "UPI", "IMPS", "NEFT", "Bill payment"],
        "truth": {"root_service": "ingress", "category": "ingress_rate_limit", "origin": "ingress",
                  "summary": "An ingress configuration change cut the per-client rate limit from 50 to 5 requests per second, so the gateway rejected traffic with 429/503 before it reached either app."},
        "customer": {
            "title": "Error 'too many requests' or 'service unavailable'",
            "steps": ["Wait a minute and try again once; repeated taps make the error last longer.",
                      "Check the transaction history before repeating a payment; rejected requests never reach your account."],
            "next": "If the error continues for more than 30 minutes, use the other channel or contact support.",
        },
        "runbook": {
            "title": "Runbook: ingress rejecting traffic (429/503) after a config change",
            "steps": ["Confirm 429/503 in ingress.log with no upstream, 'limiting requests' errors, and no matching errors in either app; look for a recent ConfigMap update event.",
                      "Revert the ingress ConfigMap, confirm the controller reloaded, and watch 2xx rates recover on both channels."],
            "next": "Require review for ingress rate-limit changes and test them in staging with production-like traffic.",
        },
        "postmortem": {
            "title": "Postmortem INC-07: ingress rate limit set to 5 requests per second",
            "steps": ["Timeline: a ConfigMap change meant for a test namespace reduced limit-rps from 50 to 5 in production at 16:45.",
                      "Root cause: rate limiting applied per client IP behind carrier NAT, where thousands of customers share one IP; both apps were healthy."],
            "next": "Actions: change reverted, limits keyed on device/session, policy check in the deployment pipeline.",
        },
    },
    {
        "id": "INC-08", "start": "18:00", "minutes": 24, "seed": 808,
        "reported": "Transfers and logins failing; database errors on both channels",
        "channels": ["mobile", "netbanking"], "journeys": ["Login", "UPI", "IMPS", "NEFT"],
        "truth": {"root_service": "netbanking", "category": "db_connection_pool_exhaustion", "origin": "netbanking",
                  "summary": "A Netbanking code path leaked database connections; it filled PostgreSQL max_connections, so Mobile Banking could not open connections either."},
        "customer": {
            "title": "Login or transfer fails with a technical error",
            "steps": ["Try again after a few minutes; requests that fail with a technical error do not debit your account.",
                      "Check your transaction history before retrying a payment that you started when the error appeared."],
            "next": "If money was debited for a failed transfer, raise a complaint with the transaction reference.",
        },
        "runbook": {
            "title": "Runbook: database connection pool exhaustion",
            "steps": ["Confirm 'too many clients already' in postgres.log, HikariPool leak-detection warnings in netbanking.log and pool timeouts in mobile.jsonl.",
                      "Restart the leaking Netbanking pods to release connections, then cap each application's connections with a per-role limit."],
            "next": "Put PgBouncer in front of PostgreSQL and enable Hikari leak detection in all environments.",
        },
        "postmortem": {
            "title": "Postmortem INC-08: Netbanking connection leak exhausted PostgreSQL",
            "steps": ["Timeline: release 3.8.1 opened a connection in the statement service without closing it on an error path; 300 connections were used up by 18:00.",
                      "Root cause: the connection leak plus no per-application connection limit on the shared database."],
            "next": "Actions: try-with-resources fix, CONNECTION LIMIT per role, PgBouncer transaction pooling.",
        },
    },
    {
        "id": "INC-09", "start": "19:15", "minutes": 21, "seed": 909,
        "reported": "Card payments and bill payments failing on both channels",
        "channels": ["mobile", "netbanking"], "journeys": ["Card payment", "Bill payment"],
        "truth": {"root_service": "card-switch-tls", "category": "tls_certificate_expiry", "origin": "platform",
                  "summary": "The mTLS client certificate for the card switch expired at 19:15; every card and bill payment failed the TLS handshake on both channels."},
        "customer": {
            "title": "Card or bill payment fails at the payment step",
            "steps": ["Wait and retry later; payments rejected at the payment step are not charged to your card or account.",
                      "If you see a debit for a failed card payment, it is usually a temporary hold that is released automatically."],
            "next": "Raise a dispute with the transaction reference if the hold is not released within 7 working days.",
        },
        "runbook": {
            "title": "Runbook: expired TLS certificate for the card switch",
            "steps": ["Confirm CertificateExpiredException in netbanking.log and CERT_HAS_EXPIRED in mobile.jsonl, limited to card and bill-payment routes.",
                      "Install the renewed client certificate in the card-switch mTLS secret, restart the clients, and confirm handshakes succeed."],
            "next": "Track every certificate's expiry date with alerts 30, 14 and 3 days before expiry.",
        },
        "postmortem": {
            "title": "Postmortem INC-09: card-switch certificate expired",
            "steps": ["Timeline: the mTLS client certificate expired at 19:15; card and bill payments failed until the renewed certificate was installed.",
                      "Root cause: certificate renewal tracked in a spreadsheet, with no automated expiry monitoring."],
            "next": "Actions: cert-manager for renewal, expiry alerts, quarterly certificate inventory review.",
        },
    },
    {
        "id": "INC-10", "start": "20:30", "minutes": 20, "seed": 1010,
        "reported": "Customers report being debited twice for one transfer",
        "channels": ["mobile"], "journeys": ["IMPS", "UPI"],
        "truth": {"root_service": "mobile", "category": "duplicate_debit_retry", "origin": "mobile",
                  "summary": "Slow payment responses made the Mobile Banking BFF retry transfers after its 10 s timeout without an idempotency key, posting a second debit; reconciliation reversed the duplicates."},
        "customer": {
            "title": "Debited twice for one transfer",
            "steps": ["Check whether both debits carry the same transaction reference; a duplicate for the same reference is reversed automatically.",
                      "Do not raise a chargeback for the duplicate yet; the reversal is normally credited within 1 working day."],
            "next": "If the duplicate is not reversed within 5 working days, raise a complaint with the transaction reference.",
        },
        "runbook": {
            "title": "Runbook: duplicate debits from client retries",
            "steps": ["Find transaction references with two 'debit posted' events in mobile.jsonl and the retry lines that caused them; check the reconciliation job output.",
                      "Disable automatic retry on money-moving routes, and run the reconciliation job to reverse every duplicate debit."],
            "next": "Require an idempotency key on every debit and reject duplicates in the payment service.",
        },
        "postmortem": {
            "title": "Postmortem INC-10: retries without idempotency caused double debits",
            "steps": ["Timeline: payment responses slowed to 12 s; the Mobile BFF timed out at 10 s and retried with a new request id, and both requests posted a debit.",
                      "Root cause: automatic retry on a non-idempotent debit call; reconciliation caught and reversed the duplicates."],
            "next": "Actions: idempotency keys, no automatic retry for debits, customer notification when a duplicate is reversed.",
        },
    },
]

GENERAL_DOCS = [
    ("customer", "Money debited but transaction failed: reversal timelines",
     ["Check the transaction status first; a failed transaction that debited your account is reversed automatically.",
      "UPI and IMPS reversals usually arrive within 1 working day (T+1); card holds are released within 7 working days."],
     "If the reversal is late, raise a complaint with the transaction reference; late reversals may carry compensation."),
    ("customer", "Check whether a bank service is down",
     ["Check the service status in the help desk chat or the bank's status page before retrying a payment several times.",
      "If one channel is down, use the other one (Netbanking or the mobile app) for urgent payments."],
     "Note the time and the error message; it helps support link your problem to a known incident."),
    ("customer", "Find your transaction reference number",
     ["Open the transaction in your history; the reference appears on the details screen, starting with TXN.",
      "Share only the reference with the help desk, never your OTP, PIN, password or full card number."],
     "Use the reference to check the status of a failed or pending payment here in the chat."),
    ("internal", "Platform map: Netbanking, Mobile Banking and shared services",
     ["Netbanking is a Java Spring Boot app writing multi-line text logs; the Mobile Banking BFF is Node.js writing JSON logs; both sit behind one ingress gateway.",
      "Both apps share the PostgreSQL corebank database, the Redis cache and the NAT gateway to the UPI, IMPS and card switches, so one app can starve the other."],
     "Start every RCA from the shared components: database, cache, NAT gateway, cluster nodes and ingress."),
    ("internal", "Correlating Spring Boot and Node.js logs",
     ["Join events across sources on traceId (propagated by the ingress gateway) and on the transaction reference (txnRef).",
      "Fold Java stack traces into the event above them, parse JSON lines as structured events, and bucket everything per minute to find the first anomaly."],
     "The component whose anomaly starts first and explains the others is the root-cause candidate; confirm with its own logs."),
    ("internal", "Incident severity and customer communication",
     ["Sev-1: money movement failing for many customers; post a status update within 15 minutes and every 30 minutes after.",
      "Tell customers what is affected, that failed debits are reversed automatically, and never ask them for credentials."],
     "Close the incident only after the reversal job has run for every debited-but-failed transaction."),
]
