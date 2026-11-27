"""Parse seven incompatible log formats into one event schema.

Event = dict(ts, source, component, level, msg, trace, ref, route, status, latency_ms, raw, fields)

The two hard cases from the brief:
  * Netbanking (Spring Boot) writes multi-line events: a Java stack trace belongs to the line above it, so
    every line that does not start with a timestamp is folded into the previous event.
  * Mobile Banking (Node.js) writes one JSON object per line, but a crashing V8 process writes raw text
    ("FATAL ERROR: ... JavaScript heap out of memory") into the same stream; those lines become events too.
"""
from datetime import datetime
import json
import re

LEVELS = {"TRACE": "DEBUG", "DEBUG": "DEBUG", "INFO": "INFO", "LOG": "INFO", "NOTICE": "INFO", "WARN": "WARN", "WARNING": "WARN",
          "ERROR": "ERROR", "FATAL": "FATAL", "PANIC": "FATAL", "NORMAL": "INFO", "error": "ERROR", "warn": "WARN", "info": "INFO", "fatal": "FATAL"}
KV = re.compile(r"(\w+)=(\S+)")


def event(ts, source, component, level, msg, raw, **extra):
    e = {"ts": ts, "source": source, "component": component, "level": LEVELS.get(level, level), "msg": msg, "trace": None, "ref": None,
         "route": None, "status": None, "latency_ms": None, "raw": raw, "fields": {}}
    e.update(extra)
    return e


NB_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\s+(\w+) \d+ --- \[\s*([^\]]+)\] (\S+)\s*: (.*)$")
NB_HTTP = re.compile(r"(GET|POST|PUT|DELETE) (\S+)(?: failed)? status=(\d+) took=(\d+)ms")


def parse_netbanking(text):
    events = []
    for line in text.splitlines():
        m = NB_LINE.match(line)
        if not m:
            if events and line.strip():
                events[-1]["raw"] += "\n" + line
                events[-1]["fields"].setdefault("stack", []).append(line.strip())
            continue
        ts, level, thread, logger, msg = m.groups()
        e = event(datetime.strptime(ts, "%Y-%m-%d %H:%M:%S.%f"), "netbanking.log", "netbanking", level, msg, line)
        e["fields"] = {"logger": logger, "thread": thread.strip()}
        kv = dict(KV.findall(msg))
        e["trace"], e["ref"] = kv.get("traceId"), kv.get("txnRef")
        h = NB_HTTP.search(msg)
        if h:
            e["route"], e["status"], e["latency_ms"] = h.group(2), int(h.group(3)), int(h.group(4))
        events.append(e)
    return events


def parse_mobile(text):
    events, last_ts = [], None
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            ts = datetime.fromisoformat(obj["time"]).replace(tzinfo=None)
            last_ts = ts
            e = event(ts, "mobile.jsonl", "mobile", obj.get("level", "info"), obj.get("msg", ""), line,
                      trace=obj.get("traceId"), ref=obj.get("txnRef"), route=obj.get("route"), status=obj.get("status"), latency_ms=obj.get("latencyMs"))
            e["fields"] = {k: v for k, v in obj.items() if k not in ("time", "level", "msg", "traceId", "txnRef", "route", "status", "latencyMs")}
            if isinstance(obj.get("err"), dict):
                e["msg"] += f": {obj['err'].get('code')} {obj['err'].get('message')}"
            events.append(e)
        except (ValueError, KeyError):
            # raw V8 / process output inside a JSON log stream
            if last_ts is not None:
                level = "FATAL" if "FATAL" in line else "ERROR"
                events.append(event(last_ts, "mobile.jsonl", "mobile", level, line.strip(), line, fields={"non_json": True}))
    return events


ING_ACCESS = re.compile(r'^(\S+) - - \[([^\]]+)\] "(\S+) (\S+) [^"]*" (\d{3}) (\d+) "[^"]*" "([^"]*)" ([\d.]+) upstream=(\S+) trace=(\S+)')
ING_ERROR = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) \[(\w+)\] (.*)$")


def parse_ingress(text):
    events = []
    for line in text.splitlines():
        m = ING_ACCESS.match(line)
        if m:
            ip, ts, method, path, status, size, ua, rt, upstream, trace = m.groups()
            status = int(status)
            level = "ERROR" if status >= 500 else "WARN" if status >= 400 else "INFO"
            e = event(datetime.strptime(ts.split()[0], "%d/%b/%Y:%H:%M:%S"), "ingress.log", "ingress", level, f"{method} {path} {status}", line,
                      trace=trace, route=path, status=status, latency_ms=round(float(rt) * 1000))
            e["fields"] = {"upstream": upstream, "channel": "mobile" if "BankApp" in ua else "netbanking"}
            events.append(e)
            continue
        m = ING_ERROR.match(line)
        if m:
            events.append(event(datetime.strptime(m.group(1), "%Y/%m/%d %H:%M:%S"), "ingress.log", "ingress", m.group(2).upper(), m.group(3), line))
    return events


K8S = re.compile(r"^(\S+) (\w+)\s+(\S+)\s+(\S+) (.*)$")


def parse_k8s(text):
    events = []
    for line in text.splitlines():
        m = K8S.match(line)
        if not m:
            continue
        ts, kind, reason, obj, msg = m.groups()
        target = obj.split("/", 1)[-1]
        component = "netbanking" if target.startswith("netbanking") else "mobile" if target.startswith("mobile-bff") else \
            "ingress" if "ingress" in target else "node" if obj.startswith("node/") else "kubernetes"
        e = event(datetime.fromisoformat(ts).replace(tzinfo=None), "k8s-events.log", component, "WARN" if kind == "Warning" else "INFO", f"{reason} {obj} {msg}", line)
        e["fields"] = {"reason": reason, "object": obj}
        events.append(e)
    return events


NAT = re.compile(r"^(\S+) (\S+) (\w+) (.*)$")


def parse_nat(text):
    events = []
    for line in text.splitlines():
        m = NAT.match(line)
        if m:
            ts, host, level, msg = m.groups()
            e = event(datetime.fromisoformat(ts).replace(tzinfo=None), "nat-gateway.log", "nat-gateway", level, msg, line)
            e["fields"] = dict(KV.findall(msg))
            events.append(e)
    return events


PG = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \w+ \[(\d+)\] user=([^,]*),db=([^,]*),app=(\S*) (\w+):\s+(.*)$")


def parse_postgres(text):
    events = []
    for line in text.splitlines():
        m = PG.match(line)
        if m and m.group(6) not in ("DETAIL", "STATEMENT", "HINT", "CONTEXT"):
            ts, pid, user, db, app, level, msg = m.groups()
            e = event(datetime.strptime(ts, "%Y-%m-%d %H:%M:%S.%f"), "postgres.log", "postgres", level, msg, line)
            e["fields"] = {"pid": pid, "user": user, "app": app}
            d = re.search(r"duration: ([\d.]+) ms", msg)
            if d:
                e["latency_ms"] = float(d.group(1))
            events.append(e)
        elif events and line.strip():
            events[-1]["raw"] += "\n" + line
            events[-1]["fields"].setdefault("detail", []).append(m.group(7) if m else line.strip())
    return events


REDIS = re.compile(r"^\d+:[MSCX] (\d\d \w{3} \d{4} \d\d:\d\d:\d\d\.\d{3}) ([*#.-]) (.*)$")


def parse_redis(text):
    events = []
    for line in text.splitlines():
        m = REDIS.match(line)
        if m:
            ts, mark, msg = m.groups()
            e = event(datetime.strptime(ts, "%d %b %Y %H:%M:%S.%f"), "redis.log", "redis", "WARN" if mark == "#" else "INFO", msg, line)
            e["fields"] = dict(KV.findall(msg))
            events.append(e)
    return events


PARSERS = {"netbanking.log": parse_netbanking, "mobile.jsonl": parse_mobile, "ingress.log": parse_ingress, "k8s-events.log": parse_k8s,
           "nat-gateway.log": parse_nat, "postgres.log": parse_postgres, "redis.log": parse_redis}


def parse_bundle(folder):
    """All events of one bundle, sorted by time. Returns (events, per-source counts of raw lines and events)."""
    events, stats = [], {}
    for name, parser in PARSERS.items():
        path = folder / name
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        parsed = parser(text)
        stats[name] = {"lines": text.count("\n"), "events": len(parsed)}
        events += parsed
    events.sort(key=lambda e: e["ts"])
    for i, e in enumerate(events):
        e["id"] = i
    return events, stats
