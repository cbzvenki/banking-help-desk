"""Cross-format log correlation and root-cause analysis for the shared Netbanking + Mobile Banking platform.

Pipeline for one incident bundle (all deterministic, no model calls, so it is cheap, fast and testable):

  1. parse      seven formats -> one event schema                                     (parsers.py)
  2. signals    ~30 detectors turn raw events into typed signals (slow query, deadlock,
                OOMKilled, SNAT port failure, CERT_HAS_EXPIRED, duplicate debit, ...)
  3. anomalies  per source, per minute error counts vs. the pre-incident baseline (mean + 3 sd)
  4. correlate  join events across formats on traceId and txnRef; impact per channel / journey
  5. rank       generic failure-mode hypotheses scored on evidence strength, supporting signals,
                temporal precedence (a root cause starts before its symptoms) and topology coverage
  6. explain    timeline, evidence lines, customer-safe status message, engineer summary

The engine never reads truth.json. The language model is used on top of this (agent tools), to explain
results and pull the matching runbook from the RAG library, not to read 3,000 log lines.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import re
import statistics

from .parsers import parse_bundle

ROUTES = {"/api/v2/upi/pay": ("mobile", "UPI"), "/api/v2/transfer/imps": ("mobile", "IMPS"), "/api/v2/auth/login": ("mobile", "Login"),
          "/api/v2/auth/otp/verify": ("mobile", "OTP"), "/api/v2/accounts/summary": ("mobile", "Accounts"), "/api/v2/cards/pay": ("mobile", "Card payment"),
          "/api/v2/bills/pay": ("mobile", "Bill payment"), "/nb/transfer/neft": ("netbanking", "NEFT"), "/nb/transfer/imps": ("netbanking", "IMPS"),
          "/nb/login": ("netbanking", "Login"), "/nb/otp/verify": ("netbanking", "OTP"), "/nb/statement/export": ("netbanking", "Statement"),
          "/nb/accounts": ("netbanking", "Accounts"), "/nb/cards/pay": ("netbanking", "Card payment"), "/nb/billpay": ("netbanking", "Bill payment")}
COMPONENTS = ["ingress", "netbanking", "mobile", "postgres", "redis", "nat-gateway", "kubernetes"]
SOURCE_ORDER = ["ingress.log", "netbanking.log", "mobile.jsonl", "postgres.log", "redis.log", "nat-gateway.log", "k8s-events.log"]


# ---- 2. signal detectors ---------------------------------------------------------------------------
def _app_of(e):
    return {"netbanking": "netbanking", "mobile-bff": "mobile"}.get(e["fields"].get("app"), e["fields"].get("app") or e["component"])


DETECTORS = [
    # name, label, predicate(event) -> bool, where the signal lives
    ("pg_slow_query", "Slow queries (>10 s) on PostgreSQL", lambda e: e["source"] == "postgres.log" and (e["latency_ms"] or 0) > 10000, "postgres"),
    ("pg_temp_files", "Large temporary files (disk sorts)", lambda e: e["source"] == "postgres.log" and "temporary file" in e["msg"], "postgres"),
    ("pg_statement_timeout", "Statement timeouts", lambda e: e["source"] == "postgres.log" and "statement timeout" in e["msg"], "postgres"),
    ("pg_lock_wait", "Lock waits on rows", lambda e: e["source"] == "postgres.log" and "still waiting for" in e["msg"], "postgres"),
    ("pg_deadlock", "Deadlocks", lambda e: e["source"] == "postgres.log" and "deadlock detected" in e["msg"], "postgres"),
    ("pg_too_many_clients", "Connection slots exhausted", lambda e: e["source"] == "postgres.log" and re.search(r"too many clients|connection slots are reserved", e["msg"]), "postgres"),
    ("batch_job", "Batch job running in business hours", lambda e: e["source"] == "netbanking.log" and "Job" in e["fields"].get("logger", "") and "run started" in e["msg"], "netbanking"),
    ("jvm_gc_pause", "Long JVM GC pauses", lambda e: e["source"] == "netbanking.log" and "GC pause" in e["msg"] and e["level"] == "WARN", "netbanking"),
    ("jvm_heap_high", "JVM heap above 90%", lambda e: e["source"] == "netbanking.log" and _ratio(e["msg"], r"heapUsed=(\d+)MiB heapMax=(\d+)MiB") > 0.9, "netbanking"),
    ("jvm_oom", "java.lang.OutOfMemoryError", lambda e: e["source"] == "netbanking.log" and "OutOfMemoryError" in e["raw"], "netbanking"),
    ("hikari_leak", "Connection leaks detected (Hikari)", lambda e: e["source"] == "netbanking.log" and "leak detection" in e["msg"], "netbanking"),
    ("hikari_timeout", "Connection pool timeouts", lambda e: "Connection is not available" in e["raw"] or "53300" in e["msg"], None),
    ("node_heap_oom", "Node.js heap out of memory", lambda e: e["source"] == "mobile.jsonl" and "heap out of memory" in e["msg"], "mobile"),
    ("k8s_oomkilled", "Pods OOMKilled", lambda e: e["source"] == "k8s-events.log" and e["fields"].get("reason") == "OOMKilled", None),
    ("k8s_crashloop", "CrashLoopBackOff", lambda e: e["source"] == "k8s-events.log" and e["fields"].get("reason") == "BackOff", None),
    ("k8s_evicted", "Pods evicted (node memory pressure)", lambda e: e["source"] == "k8s-events.log" and e["fields"].get("reason") in ("Evicted", "NodeHasInsufficientMemory"), None),
    ("k8s_rollout", "New release rolled out", lambda e: e["source"] == "k8s-events.log" and e["fields"].get("reason") == "ScalingReplicaSet" and "image" in e["msg"], None),
    ("config_change", "Configuration change", lambda e: e["source"] == "k8s-events.log" and e["fields"].get("reason") == "UPDATE" and "configmap" in e["msg"].lower(), None),
    ("redis_evicting", "Redis evicting keys at maxmemory", lambda e: e["source"] == "redis.log" and ("evicting keys" in e["msg"] or int(e["fields"].get("evicted_keys_delta", 0) or 0) > 0), "redis"),
    ("cache_large_values", "Large values written to the shared cache", lambda e: "StatementCache" in e["fields"].get("logger", "") and "sizeKb" in e["msg"], "netbanking"),
    ("session_missing", "Sessions missing from cache", lambda e: re.search(r"SESSION_NOT_FOUND|session expired: attribute store returned null", e["msg"]), None),
    ("otp_missing", "OTPs missing from cache", lambda e: re.search(r"OTP_NOT_FOUND|OTP verification failed: key not found", e["msg"]), None),
    ("nat_port_failure", "SNAT port allocation failures", lambda e: e["source"] == "nat-gateway.log" and "port allocation failed" in e["msg"], "nat-gateway"),
    ("nat_ports_high", "SNAT ports above 85% in use", lambda e: e["source"] == "nat-gateway.log" and _ratio(e["msg"], r"snat_ports_in_use=(\d+)/(\d+)") > 0.85, "nat-gateway"),
    ("switch_timeout", "Timeouts calling the payment switch", lambda e: re.search(r"ETIMEDOUT \S*switch|Connect to \S*switch\S* failed", e["raw"]), None),
    ("ingress_429", "Ingress rejecting requests (429 / limiting)", lambda e: e["source"] == "ingress.log" and (e["status"] == 429 or "limiting requests" in e["msg"]), "ingress"),
    ("ingress_no_upstream", "5xx at ingress with no upstream", lambda e: e["source"] == "ingress.log" and (e["status"] or 0) >= 502 and e["fields"].get("upstream") == "-", "ingress"),
    ("tls_expired", "TLS certificate expired", lambda e: re.search(r"CERT_HAS_EXPIRED|CertificateExpiredException|certificate has expired", e["raw"]), None),
    ("retry_without_idempotency", "Client retries without idempotency key", lambda e: e["source"] == "mobile.jsonl" and "retrying" in e["msg"] and e["fields"].get("idempotencyKey") is None and "attempt" in e["fields"], "mobile"),
    ("app_upstream_timeout", "Upstream query timeouts in the apps", lambda e: re.search(r"query timeout|QueryTimeoutException", e["raw"]), None),
]


def _ratio(text, pattern):
    m = re.search(pattern, text)
    return int(m.group(1)) / int(m.group(2)) if m else 0.0


def detect(events):
    signals = {}
    for e in events:
        for name, label, pred, where in DETECTORS:
            try:
                hit = pred(e)
            except (TypeError, ValueError):
                hit = False
            if hit:
                s = signals.setdefault(name, {"name": name, "label": label, "count": 0, "first": e["ts"], "last": e["ts"], "components": Counter(),
                                              "apps": Counter(), "samples": [], "per_min": Counter()})
                s["count"] += 1
                s["per_min"][_minute(e["ts"])] += 1
                s["last"] = e["ts"]
                s["components"][where or e["component"]] += 1
                if e["source"] == "k8s-events.log":
                    s["apps"][e["component"]] += 1
                elif e["source"] == "postgres.log":
                    s["apps"][_app_of(e)] += 1
                else:
                    s["apps"][e["component"]] += 1
                if len(s["samples"]) < 3 or (len(s["samples"]) < 5 and s["samples"][-1]["source"] != e["source"]):
                    s["samples"].append({"id": e["id"], "source": e["source"], "ts": e["ts"].strftime("%H:%M:%S"), "raw": e["raw"][:900]})
    # duplicate debits: one transaction reference with two 'debit posted' events
    debits = Counter(e["ref"] for e in events if e["ref"] and "debit posted" in e["msg"])
    dupes = [r for r, n in debits.items() if n > 1]
    if dupes:
        evs = [e for e in events if e["ref"] in set(dupes) and "debit posted" in e["msg"]]
        signals["duplicate_debit"] = {"name": "duplicate_debit", "label": "Same transaction debited twice", "count": len(dupes), "first": evs[0]["ts"],
                                      "last": evs[-1]["ts"], "components": Counter({evs[0]["component"]: len(dupes)}), "apps": Counter(e["component"] for e in evs),
                                      "samples": [{"id": e["id"], "source": e["source"], "ts": e["ts"].strftime("%H:%M:%S"), "raw": e["raw"][:900]} for e in evs[:3]],
                                      "per_min": Counter(_minute(e["ts"]) for e in evs), "refs": dupes}
    for s in signals.values():   # onset = first minute with a burst, so one stray event does not start an incident
        need = max(1, SCALE.get(s["name"], 3) // 10)
        s["onset"] = next((m for m in sorted(s["per_min"]) if s["per_min"][m] >= need), s["first"])
    return signals


# ---- 5. failure-mode hypotheses (generic, written from the runbooks, not from any one incident) ------------
HYPOTHESES = [
    {"category": "heavy_db_query", "label": "Heavy query saturating the shared database", "root": "postgres",
     "required": ["pg_slow_query"], "support": ["pg_temp_files", "pg_statement_timeout", "app_upstream_timeout"], "contra": ["pg_too_many_clients", "pg_deadlock"],
     "explains": ["postgres", "netbanking", "mobile", "ingress"]},
    {"category": "db_lock_contention", "label": "Lock contention / deadlocks on the shared database", "root": "postgres",
     "required": ["pg_lock_wait", "pg_deadlock"], "support": ["batch_job"], "contra": ["pg_slow_query"], "explains": ["postgres", "netbanking", "mobile", "ingress"]},
    {"category": "memory_leak", "label": "Memory leak in Netbanking (GC pauses, OOMKills) starving neighbours", "root": "netbanking",
     "required": ["jvm_gc_pause", "jvm_oom"], "support": ["jvm_heap_high", "k8s_oomkilled", "k8s_evicted"], "contra": ["node_heap_oom"],
     "explains": ["netbanking", "kubernetes", "mobile", "ingress"]},
    {"category": "pod_crashloop", "label": "Mobile Banking pods crash-looping after a release", "root": "mobile",
     "required": ["node_heap_oom", "k8s_crashloop"], "support": ["k8s_rollout", "k8s_oomkilled", "ingress_no_upstream"], "contra": ["jvm_oom"],
     "explains": ["mobile", "kubernetes", "ingress"]},
    {"category": "cache_eviction", "label": "Redis at maxmemory evicting sessions and OTPs", "root": "redis",
     "required": ["redis_evicting"], "support": ["session_missing", "otp_missing", "cache_large_values"], "contra": [],
     "explains": ["redis", "netbanking", "mobile", "ingress"]},
    {"category": "nat_port_exhaustion", "label": "NAT gateway out of SNAT ports to the payment switches", "root": "nat-gateway",
     "required": ["nat_port_failure"], "support": ["switch_timeout", "nat_ports_high"], "contra": [], "explains": ["nat-gateway", "netbanking", "mobile"]},
    {"category": "ingress_rate_limit", "label": "Ingress gateway rejecting traffic (rate limit)", "root": "ingress",
     "required": ["ingress_429"], "support": ["config_change"], "contra": [], "explains": ["ingress"]},
    {"category": "db_connection_pool_exhaustion", "label": "Database connections exhausted by a connection leak", "root": "netbanking",
     "required": ["pg_too_many_clients", "hikari_leak"], "support": ["hikari_timeout", "k8s_rollout"], "contra": ["pg_slow_query"],
     "explains": ["postgres", "netbanking", "mobile", "ingress"]},
    {"category": "tls_certificate_expiry", "label": "Expired TLS certificate to the card switch", "root": "card-switch-tls",
     "required": ["tls_expired"], "support": [], "contra": [], "explains": ["netbanking", "mobile", "ingress"]},
    {"category": "duplicate_debit_retry", "label": "Client retries without idempotency causing duplicate debits", "root": "mobile",
     "required": ["duplicate_debit", "retry_without_idempotency"], "support": [], "contra": [], "explains": ["mobile"]},
]
SCALE = {"ingress_429": 40, "switch_timeout": 10, "pg_deadlock": 5, "pg_slow_query": 8, "redis_evicting": 4}   # events needed for full strength
CATEGORY_LABEL = {h["category"]: h["label"] for h in HYPOTHESES}

CUSTOMER_MESSAGES = {   # customer-safe wording: what is affected, what happens to the money, what to do
    "heavy_db_query": "Transfers were slow or timed out because of a problem on the bank's side. Failed transfers were not completed; if money was debited, it is reversed automatically, usually within 1 working day.",
    "db_lock_contention": "Some transfers failed with 'please try again' because of a problem on the bank's side. Failed transfers do not debit your account; you can retry once the app shows the transfer as failed.",
    "memory_leak": "The bank's systems were unstable, so the app and Netbanking showed errors or logged people out. Your money is not affected by a log-out; check your history before repeating a payment.",
    "pod_crashloop": "The mobile app could not connect because of a problem with a bank update. Netbanking kept working. No action is needed from you; payments started before the outage show their final status in your history.",
    "cache_eviction": "Some people were logged out and some OTPs were rejected because of a problem on the bank's side. No payment completes without a valid OTP, so no money left your account. Request a new OTP and try again.",
    "nat_port_exhaustion": "UPI and IMPS payments were delayed because the bank could not reach the payment network. Pending payments either complete or are reversed automatically, usually within 1 working day (T+1). Please do not pay again yet.",
    "ingress_rate_limit": "Many requests were rejected with 'too many requests' because of a configuration problem at the bank. Rejected requests never reached your account. Wait a minute and try again once.",
    "db_connection_pool_exhaustion": "Logins and transfers failed with a technical error because of a problem on the bank's side. Requests that failed with a technical error do not debit your account.",
    "tls_certificate_expiry": "Card and bill payments failed at the payment step because of a problem on the bank's side. These payments were not charged; any temporary hold is released automatically.",
    "duplicate_debit_retry": "Some transfers were debited twice because of a retry problem in the app. The duplicate debit is reversed automatically, usually within 1 working day; you do not need to raise a chargeback.",
}


def _minute(ts):
    return ts.replace(second=0, microsecond=0)


def _bad(e):
    if e["source"] == "ingress.log":
        return (e["status"] or 0) >= 400 or e["level"] == "ERROR"
    if e["source"] == "mobile.jsonl" and e["fields"].get("outcome") == "PENDING":
        return True
    return e["level"] in ("WARN", "ERROR", "FATAL") or ("PENDING" in e["msg"])


@lru_cache(maxsize=64)
def analyze_folder(folder):
    folder = Path(folder)
    bundle = json.loads((folder / "bundle.json").read_text(encoding="utf-8"))
    events, stats = parse_bundle(folder)
    w0 = datetime.fromisoformat(bundle["window"]["start"])
    w1 = datetime.fromisoformat(bundle["window"]["end"])
    minutes = [w0 + timedelta(minutes=i) for i in range(int((w1 - w0).total_seconds() // 60))]
    idx = {m: i for i, m in enumerate(minutes)}

    # 3. anomalies per source per minute -----------------------------------------------------------------
    matrix = {s: [0] * len(minutes) for s in SOURCE_ORDER}
    for e in events:
        i = idx.get(_minute(e["ts"]))
        if i is not None and e["source"] in matrix and _bad(e):
            matrix[e["source"]][i] += 1
    baseline_n = 8
    anomalies = {}
    for src, row in matrix.items():
        base = row[:baseline_n]
        mean, sd = statistics.mean(base), statistics.pstdev(base)
        limit = mean + 3 * sd + 2
        hot = [i for i, v in enumerate(row) if v > limit and i >= baseline_n]
        if hot:
            anomalies[src] = {"first": minutes[hot[0]], "last": minutes[hot[-1]], "peak": max(row), "minutes": len(hot), "limit": round(limit, 1)}

    # traffic, error rate and latency per channel per minute (from the ingress, which sees every request)
    traffic = {ch: {"requests": [0] * len(minutes), "errors": [0] * len(minutes), "lat": [[] for _ in minutes]} for ch in ("mobile", "netbanking")}
    impact = defaultdict(lambda: {"requests": 0, "failed": 0, "pending": 0})
    for e in events:
        if e["source"] != "ingress.log" or e["status"] is None:
            continue
        ch, journey = ROUTES.get(e["route"], (e["fields"].get("channel"), "Other"))
        i = idx.get(_minute(e["ts"]))
        if i is None or ch not in traffic:
            continue
        t = traffic[ch]
        t["requests"][i] += 1
        t["errors"][i] += e["status"] >= 400
        t["lat"][i].append(e["latency_ms"])
    signals = detect(events)

    # 5. rank hypotheses -------------------------------------------------------------------------------
    symptom_onsets = [a["first"] for s, a in anomalies.items() if s in ("mobile.jsonl", "netbanking.log", "ingress.log")]
    symptom_onset = min(symptom_onsets) if symptom_onsets else None
    ranked = []
    for h in HYPOTHESES:
        if not all(signals.get(r, {}).get("count", 0) for r in h["required"]):
            present = [r for r in h["required"] if signals.get(r)]
            if not present:
                continue
        strength = sum(min(1.0, signals.get(r, {}).get("count", 0) / SCALE.get(r, 3)) for r in h["required"]) / len(h["required"])
        support = sum(1 for s in h["support"] if s in signals) / len(h["support"]) if h["support"] else 1.0
        contra = sum(min(1.0, signals.get(s, {}).get("count", 0) / (2 * SCALE.get(s, 3))) for s in h["contra"])
        onset = min(signals[r]["onset"] for r in h["required"] if r in signals)
        precedence = 1.0 if symptom_onset is None or onset <= symptom_onset + timedelta(minutes=1) else 0.4
        anomalous = {c for s, a in anomalies.items() for c in [SRC_COMPONENT[s]]}
        coverage = len(anomalous & set(h["explains"])) / len(anomalous) if anomalous else 0.0
        score = 0.5 * strength + 0.2 * support + 0.15 * precedence + 0.15 * coverage - 0.25 * contra
        if not all(r in signals for r in h["required"]):
            score *= 0.5
        root = h["root"]
        origin = None
        if h["category"] in ("heavy_db_query",):
            origin = signals["pg_slow_query"]["apps"].most_common(1)[0][0]
        elif h["category"] == "cache_eviction" and "cache_large_values" in signals:
            origin = "netbanking"
        elif h["category"] == "db_lock_contention" and "batch_job" in signals:
            origin = "netbanking"
        elif h["category"] == "memory_leak":
            origin = "netbanking"
        evidence = []
        for name in h["required"] + h["support"]:
            if name in signals:
                s = signals[name]
                evidence.append({"signal": name, "label": s["label"], "count": s["count"], "first": s["first"].strftime("%H:%M:%S"),
                                 "components": dict(s["components"]), "samples": s["samples"]})
        ranked.append({"category": h["category"], "label": h["label"], "root": root, "origin": origin, "score": round(max(score, 0), 3),
                       "strength": round(strength, 2), "support": round(support, 2), "precedence": precedence, "coverage": round(coverage, 2),
                       "onset": onset.strftime("%H:%M:%S"), "evidence": evidence})
    ranked.sort(key=lambda h: -h["score"])
    top = ranked[0] if ranked else None
    total = sum(h["score"] for h in ranked) or 1
    for h in ranked:
        h["confidence"] = round(h["score"] / total, 3)

    # detected incident window
    starts = [a["first"] for a in anomalies.values()]
    if top:
        onset = datetime.combine(minutes[0].date(), datetime.strptime(top["onset"], "%H:%M:%S").time())
        if not starts or onset >= min(starts) - timedelta(minutes=10):   # a leading indicator, not unrelated noise
            starts.append(onset)
    ends = [a["last"] + timedelta(minutes=1) for a in anomalies.values()]
    detected = {"start": min(starts).isoformat() if starts else None, "end": max(ends).isoformat() if ends else None}

    # impact per channel / journey during the detected window
    if detected["start"]:
        d0, d1 = datetime.fromisoformat(detected["start"]), datetime.fromisoformat(detected["end"])
        for e in events:
            if e["source"] == "ingress.log" and e["status"] is not None and d0 <= e["ts"] < d1:
                ch, journey = ROUTES.get(e["route"], (e["fields"].get("channel"), "Other"))
                k = f"{ch}|{journey}"
                impact[k]["requests"] += 1
                impact[k]["failed"] += e["status"] >= 400
                impact[k]["pending"] += e["status"] == 202
    impact_rows = sorted(({"channel": k.split("|")[0], "journey": k.split("|")[1], **v, "rate": round((v["failed"] + v["pending"]) / v["requests"], 3) if v["requests"] else 0}
                          for k, v in impact.items()), key=lambda r: -r["rate"])
    affected = [r for r in impact_rows if r["rate"] >= 0.15 and r["requests"] >= 5]
    if "duplicate_debit" in signals and top and top["category"] == "duplicate_debit_retry":
        dup = Counter(ROUTES.get(e["route"], ("mobile", "Payment")) for e in events if e["ref"] in set(signals["duplicate_debit"]["refs"]) and e["route"])
        affected = [{"channel": ch, "journey": j, "requests": n, "failed": 0, "pending": 0, "duplicates": n, "rate": 0} for (ch, j), n in dup.items()]

    # 6. timeline ---------------------------------------------------------------------------------------
    timeline = []
    for s in signals.values():
        timeline.append({"ts": s["first"].strftime("%H:%M:%S"), "kind": "signal", "component": s["components"].most_common(1)[0][0],
                         "label": f"{s['label']} (first of {s['count']})", "raw": s["samples"][0]["raw"][:400] if s["samples"] else ""})
    for src, a in anomalies.items():
        timeline.append({"ts": a["first"].strftime("%H:%M:%S"), "kind": "anomaly", "component": SRC_COMPONENT[src],
                         "label": f"{src}: error volume above baseline (limit {a['limit']}/min, peak {a['peak']})", "raw": ""})
        timeline.append({"ts": (a["last"] + timedelta(minutes=1)).strftime("%H:%M:%S"), "kind": "recovery", "component": SRC_COMPONENT[src],
                         "label": f"{src}: back to baseline", "raw": ""})
    for e in events:
        if re.search(r"by ops|by operator|Rolled back|revert|rolling restart|reversal initiated for all|reversing duplicates|updated \(new client certificate", e["raw"]):
            timeline.append({"ts": e["ts"].strftime("%H:%M:%S"), "kind": "mitigation", "component": e["component"], "label": e["msg"][:160], "raw": e["raw"][:400]})
    timeline.sort(key=lambda x: x["ts"])

    # correlation: one failed request followed across formats via traceId
    chains = []
    failed_traces = [e for e in events if e["source"] in ("mobile.jsonl", "netbanking.log") and e["trace"] and e["ref"] and (_bad(e) or e["status"] == 202)][:200]
    by_trace = defaultdict(list)
    for e in events:
        if e["trace"]:
            by_trace[e["trace"]].append(e)
    seen = set()
    for e in failed_traces:
        if e["trace"] in seen or len(chains) >= 4:
            continue
        seen.add(e["trace"])
        hops = by_trace[e["trace"]]
        near = [x for x in events if x["source"] in ("postgres.log", "redis.log", "nat-gateway.log") and _bad(x) and abs((x["ts"] - e["ts"]).total_seconds()) <= 40][:2]
        chains.append({"trace": e["trace"], "ref": e["ref"], "hops": [{"source": x["source"], "ts": x["ts"].strftime("%H:%M:%S.%f")[:-3], "level": x["level"],
                                                                      "msg": x["msg"][:200], "raw": x["raw"][:600]} for x in hops + near]})

    def series(ch, key):
        return traffic[ch][key]

    p95 = {ch: [sorted(v)[int(0.95 * (len(v) - 1))] if v else 0 for v in traffic[ch]["lat"]] for ch in traffic}
    window = (datetime.fromisoformat(detected["start"]) - datetime.fromisoformat(bundle["window"]["start"])).total_seconds() / 60 if detected["start"] else None
    return {
        "id": bundle["id"], "reported": bundle["reported"], "day": bundle["day"], "window": bundle["window"], "detected": detected,
        "featured_refs": bundle.get("featured_refs", []),
        "parse": {"sources": stats, "events": len(events), "multiline_events": sum(1 for e in events if "\n" in e["raw"]),
                  "non_json_lines": sum(1 for e in events if e["fields"].get("non_json"))},
        "root_cause": ({"category": top["category"], "label": top["label"], "root": top["root"], "origin": top["origin"], "confidence": top["confidence"],
                        "score": top["score"]} if top else None),
        "hypotheses": ranked[:5], "signals": [{"name": s["name"], "label": s["label"], "count": s["count"], "first": s["first"].strftime("%H:%M:%S"), "onset": s["onset"].strftime("%H:%M:%S"),
                                                 "last": s["last"].strftime("%H:%M:%S"), "components": dict(s["components"])} for s in signals.values()],
        "anomalies": {s: {"first": a["first"].strftime("%H:%M"), "last": a["last"].strftime("%H:%M"), "peak": a["peak"], "minutes": a["minutes"]} for s, a in anomalies.items()},
        "minutes": [m.strftime("%H:%M") for m in minutes], "heatmap": {s: matrix[s] for s in SOURCE_ORDER},
        "traffic": {ch: {"requests": series(ch, "requests"), "errors": series(ch, "errors"), "p95_ms": p95[ch]} for ch in traffic},
        "impact": impact_rows, "affected": affected, "timeline": timeline, "chains": chains,
        "customer_message": CUSTOMER_MESSAGES.get(top["category"]) if top else None,
        "minutes_to_detect": None if window is None else round(window, 1),
    }


SRC_COMPONENT = {"ingress.log": "ingress", "netbanking.log": "netbanking", "mobile.jsonl": "mobile", "postgres.log": "postgres", "redis.log": "redis",
                 "nat-gateway.log": "nat-gateway", "k8s-events.log": "kubernetes"}


# ---- transaction trace (customer-facing) ---------------------------------------------------------------
REF = re.compile(r"\bTXN-(?:MB|NB)-[A-Z0-9]{6}\b", re.I)


def trace_ref_in(folder, ref):
    events, _ = parse_bundle(Path(folder))
    own = [e for e in events if e["ref"] == ref or (ref in e["raw"] and e["source"] == "netbanking.log")]
    if not own:
        return None
    traces = {e["trace"] for e in own if e["trace"]}
    related = [e for e in events if e["trace"] in traces and e not in own]
    debits = sum(1 for e in own if "debit posted" in e["msg"])
    final = [e for e in own if e["status"] is not None and e["source"] in ("mobile.jsonl", "netbanking.log")]
    status = final[-1]["status"] if final else None
    pending = any("PENDING" in e["raw"] for e in own)
    reversal = [e for e in own if "reversal" in e["msg"]]
    first = own[0]
    route = next((e["route"] for e in own if e["route"]), None)
    channel, journey = ROUTES.get(route, ("mobile" if ref.upper().startswith("TXN-MB") else "netbanking", "Payment"))
    if debits >= 2:
        outcome = "duplicate_debit_reversed" if reversal else "duplicate_debit"
    elif pending:
        outcome = "pending_reversal_initiated" if reversal else "pending"
    elif status is not None and status >= 400:
        outcome = "failed_debited" if debits else "failed_not_debited"
    elif status is not None:
        outcome = "success"
    else:
        outcome = "unknown"
    amount = next((re.search(r"amount[=\":]+([\d.]+)", e["raw"]).group(1) for e in own if re.search(r"amount[=\":]+([\d.]+)", e["raw"])), None)
    error = next((e["msg"] for e in reversed(own) if e["level"] in ("ERROR", "WARN")), None)
    return {"ref": ref, "channel": channel, "journey": journey, "time": first["ts"].strftime("%H:%M:%S"), "day": first["ts"].strftime("%Y-%m-%d"),
            "status_code": status, "debits": debits, "outcome": outcome, "amount": float(amount) if amount else None,
            "reversal": reversal[-1]["msg"] if reversal else None, "error": error,
            "events": [{"source": e["source"], "ts": e["ts"].strftime("%H:%M:%S.%f")[:-3], "level": e["level"], "msg": e["msg"][:220], "raw": e["raw"][:700]}
                       for e in sorted(own + related, key=lambda x: x["ts"])]}


OUTCOME_TEXT = {
    "success": "completed successfully",
    "failed_not_debited": "failed, and your account was not debited",
    "failed_debited": "failed after your account was debited; the amount is reversed automatically, usually within 1 working day",
    "pending": "is pending with the payment network; it will either complete or be reversed automatically, usually within 1 working day (T+1)",
    "pending_reversal_initiated": "did not get a confirmation from the payment network, so the bank has started an automatic reversal; the amount is usually credited back within 1 working day (T+1)",
    "duplicate_debit": "was debited twice; the duplicate debit is being reversed automatically",
    "duplicate_debit_reversed": "was debited twice because of a retry problem; the bank has already posted the reversal of the duplicate debit",
    "unknown": "has no final status yet",
}


class OpsData:
    """All incident bundles in data/ops-logs, with cached analyses."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.ids = sorted(p.name for p in self.folder.glob("INC-*") if (p / "bundle.json").exists()) if self.folder.exists() else []
        self._refs = None
        self.live = None   # a recorded incident replayed from the current time, for the live demo

    # ---- live replay: a recorded incident happening now ----------------------------------------
    def start_live(self, incident_id, start):
        """Replay a recorded incident from `start` (the help desk's clock) for as long as it originally lasted: customers asking
        "Is UPI down?" get it as a live disruption, and hand-overs carry its matched log error, cause and reply.
        The evidence shown to engineers is the recorded logs of that incident."""
        a = self.analysis(incident_id)
        d = a["detected"]
        if not d["start"]:
            raise ValueError(f"{incident_id} has no detected window to replay")
        length = datetime.fromisoformat(d["end"]) - datetime.fromisoformat(d["start"])
        self.live = {"id": a["id"], "start": start.replace(second=0, microsecond=0), "end": start.replace(second=0, microsecond=0) + length,
                     "recorded": f"{d['start'][:16]} to {d['end'][11:16]}"}
        return self.live_info(start)

    def stop_live(self):
        self.live = None

    def live_info(self, now):
        if not self.live:
            return None
        lv = self.live
        return {"id": lv["id"], "since": lv["start"].isoformat(timespec="minutes"), "until": lv["end"].isoformat(timespec="minutes"),
                "recorded": lv["recorded"], "active": lv["start"] <= now < lv["end"], "reported": self.analysis(lv["id"])["reported"]}

    def _live_entry(self, channel):
        a = self.analysis(self.live["id"])
        services = [r for r in a["affected"] if not channel or r["channel"] == channel]
        if not services and channel:
            return []
        return [{"id": a["id"], "category": a["root_cause"]["category"], "since": self.live["start"].strftime("%H:%M"),
                 "until": self.live["end"].strftime("%H:%M"), "affected": sorted({f"{r['channel']} {r['journey']}" for r in services}),
                 "customer_message": a["customer_message"], "live": True}]

    def live_at(self, when, channel=None):
        return self._live_entry(channel) if self.live and self.live["start"] <= when < self.live["end"] else []

    def live_on_day(self, day, channel=None):
        return self._live_entry(channel) if self.live and self.live["start"].date().isoformat() == day else []

    def analysis(self, incident_id):
        incident_id = str(incident_id).upper().strip()
        if incident_id not in self.ids:
            raise KeyError(incident_id)
        return analyze_folder(str(self.folder / incident_id))

    def overview(self):
        out = []
        for i in self.ids:
            a = self.analysis(i)
            out.append({k: a[k] for k in ("id", "reported", "day", "detected", "root_cause", "minutes_to_detect", "featured_refs", "customer_message")} |
                       {"affected": [f"{r['channel']} {r['journey']}" for r in a["affected"]], "events": a["parse"]["events"]})
        return out

    def ref_index(self):
        if self._refs is None:
            self._refs = {}
            for i in self.ids:
                text = "".join((self.folder / i / f).read_text(encoding="utf-8") for f in ("mobile.jsonl", "netbanking.log"))
                for r in set(REF.findall(text)):
                    self._refs[r.upper()] = i
        return self._refs

    def transaction(self, ref):
        ref = ref.strip().upper()
        incident_id = self.ref_index().get(ref)
        if not incident_id:
            return None
        t = trace_ref_in(self.folder / incident_id, ref)
        a = self.analysis(incident_id)
        when = datetime.fromisoformat(f"{t['day']}T{t['time']}")
        d = a["detected"]
        inside = d["start"] and datetime.fromisoformat(d["start"]) <= when < datetime.fromisoformat(d["end"]) + timedelta(minutes=10)
        t["incident"] = ({"id": incident_id, "category": a["root_cause"]["category"], "label": a["root_cause"]["label"], "customer_message": a["customer_message"],
                          "window": d} if inside and t["outcome"] != "success" else None)
        t["summary"] = f"Transaction {ref} ({t['journey']} via {'the mobile app' if t['channel'] == 'mobile' else 'Netbanking'}, {t['day']} {t['time'][:5]}) {OUTCOME_TEXT[t['outcome']]}."
        return t

    def day(self):
        """The day the incident records cover (ISO date), or None without records."""
        for i in self.ids:
            start = self.analysis(i)["detected"]["start"]
            if start:
                return start[:10]
        return None

    def status_on_day(self, channel=None):
        """Every disruption in the records (they cover one day), for 'was UPI down on 20 Nov?'."""
        out = []
        for i in self.ids:
            a = self.analysis(i)
            d = a["detected"]
            if d["start"]:
                services = [r for r in a["affected"] if not channel or r["channel"] == channel]
                if services or not channel:
                    out.append({"id": i, "category": a["root_cause"]["category"], "since": d["start"][11:16], "until": d["end"][11:16],
                                "affected": sorted({f"{r['channel']} {r['journey']}" for r in services}), "customer_message": a["customer_message"]})
        return out

    def status_at(self, when, channel=None):
        active = []
        for i in self.ids:
            a = self.analysis(i)
            d = a["detected"]
            if d["start"] and datetime.fromisoformat(d["start"]) <= when < datetime.fromisoformat(d["end"]):
                services = [r for r in a["affected"] if not channel or r["channel"] == channel]
                if services or not channel:
                    active.append({"id": i, "category": a["root_cause"]["category"], "since": d["start"][11:16], "until": d["end"][11:16],
                                   "affected": sorted({f"{r['channel']} {r['journey']}" for r in services}), "customer_message": a["customer_message"]})
        return active
