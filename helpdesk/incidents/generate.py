"""Synthetic but realistic logs for the ten transaction-failure scenarios.

    python -m helpdesk.incidents.generate            # writes data/ops-logs/INC-xx/*

Every bundle covers ~50 minutes around one incident and has seven sources, each in its native format:

  netbanking.log   Java / Spring Boot text, multi-line stack traces          (Netbanking web app)
  mobile.jsonl     Node.js JSON lines (plus the odd raw V8 crash line)      (Mobile Banking BFF)
  ingress.log      NGINX ingress access + error log                          (shared gateway)
  k8s-events.log   Kubernetes events                                         (shared cluster)
  nat-gateway.log  NAT gateway port metrics and errors                       (shared egress)
  postgres.log     PostgreSQL server log                                     (shared corebank DB)
  redis.log        Redis server log + memory stats                           (shared cache)

The generator is deterministic (seeded). It writes what each component would have logged; the cause is never
written as a label. `truth.json` holds the answer key for evaluation only and is never read by the RCA engine.
"""
from datetime import datetime, timedelta
import json
from pathlib import Path
import random
import shutil

from .scenarios import DEMO_DAY, SCENARIOS

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "ops-logs"
SOURCES = ["netbanking.log", "mobile.jsonl", "ingress.log", "k8s-events.log", "nat-gateway.log", "postgres.log", "redis.log"]

MOBILE_ROUTES = [("POST", "/api/v2/upi/pay", "UPI", 0.34), ("POST", "/api/v2/transfer/imps", "IMPS", 0.16), ("POST", "/api/v2/auth/login", "Login", 0.14),
                 ("POST", "/api/v2/auth/otp/verify", "OTP", 0.1), ("GET", "/api/v2/accounts/summary", "Accounts", 0.14),
                 ("POST", "/api/v2/cards/pay", "Card payment", 0.06), ("POST", "/api/v2/bills/pay", "Bill payment", 0.06)]
NB_ROUTES = [("POST", "/nb/transfer/neft", "NEFT", 0.2), ("POST", "/nb/transfer/imps", "IMPS", 0.17), ("POST", "/nb/login", "Login", 0.16),
             ("POST", "/nb/otp/verify", "OTP", 0.1), ("GET", "/nb/statement/export", "Statement", 0.12), ("GET", "/nb/accounts", "Accounts", 0.11),
             ("POST", "/nb/cards/pay", "Card payment", 0.07), ("POST", "/nb/billpay", "Bill payment", 0.07)]
MONEY = {"UPI", "IMPS", "NEFT", "Card payment", "Bill payment"}
BASE_MS = {"UPI": (300, 900), "IMPS": (400, 1100), "NEFT": (350, 900), "Login": (120, 380), "OTP": (60, 200), "Accounts": (80, 260),
           "Statement": (1500, 4200), "Card payment": (500, 1400), "Bill payment": (450, 1200)}
SWITCH = {"UPI": "upi-switch.npci.org.in:443", "IMPS": "imps-switch.bank.internal:443", "Card payment": "card-switch.bank.internal:443",
          "Bill payment": "card-switch.bank.internal:443"}
NB_CLASS = {"NEFT": "c.b.nb.transfer.TransferController", "IMPS": "c.b.nb.transfer.TransferController", "Login": "c.b.nb.auth.LoginController",
            "OTP": "c.b.nb.auth.OtpController", "Statement": "c.b.nb.statement.StatementController", "Accounts": "c.b.nb.account.AccountController",
            "Card payment": "c.b.nb.cards.CardPaymentController", "Bill payment": "c.b.nb.billpay.BillPayController"}
UA = {"mobile": ["BankApp/4.12.3 (Android 14)", "BankApp/4.12.3 (iOS 18.1)", "BankApp/4.12.1 (Android 13)"],
      "netbanking": ["Mozilla/5.0 (Windows NT 10.0) Chrome/131.0", "Mozilla/5.0 (Macintosh) Safari/18.1", "Mozilla/5.0 (X11; Linux) Firefox/133.0"]}


class Writer:
    def __init__(self, scenario):
        self.s = scenario
        self.rng = random.Random(scenario["seed"])
        self.lines = {src: [] for src in SOURCES}
        day = datetime.fromisoformat(DEMO_DAY)
        h, m = map(int, scenario["start"].split(":"))
        self.t_start = day.replace(hour=h, minute=m)
        self.t_end = self.t_start + timedelta(minutes=scenario["minutes"])
        self.w_start = self.t_start - timedelta(minutes=12)
        self.w_end = self.t_end + timedelta(minutes=10)
        self.truth_refs = {}
        self.nb_pods = [f"netbanking-6f8d9c-{self.tag(5)}" for _ in range(3)]
        self.mb_pods = [f"mobile-bff-5d9c7-{self.tag(5)}" for _ in range(4)]
        self.pid = 41000

    # ---- helpers ---------------------------------------------------------------------------------
    def tag(self, n, alphabet="abcdefghijklmnopqrstuvwxyz0123456789"):
        return "".join(self.rng.choice(alphabet) for _ in range(n))

    def ref(self, channel):
        while True:
            r = f"TXN-{'MB' if channel == 'mobile' else 'NB'}-" + self.tag(6, "ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
            if sum(c.isdigit() for c in r) < 5:
                return r

    def emit(self, src, t, text):
        self.lines[src].append((t, text))

    def intensity(self, t):
        """0 before the incident, ramps to 1 in the first 3 minutes, 0 after."""
        if t < self.t_start or t >= self.t_end:
            return 0.0
        return min(1.0, 0.35 + (t - self.t_start).total_seconds() / 180)

    def symptom(self, t, lag=2):
        """Symptoms in dependent services start `lag` minutes after the root cause."""
        return self.intensity(t - timedelta(minutes=lag)) if t >= self.t_start + timedelta(minutes=lag) else 0.0

    # ---- formats -----------------------------------------------------------------------------------
    @staticmethod
    def f_nb(t):
        return t.strftime("%Y-%m-%d %H:%M:%S.") + f"{t.microsecond // 1000:03d}"

    @staticmethod
    def f_iso(t, ms=True):
        return (t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}" if ms else t.strftime("%Y-%m-%dT%H:%M:%S")) + "+05:30"

    def nb(self, t, level, cls, msg, thread=None, stack=None):
        thread = thread or f"nio-8080-exec-{self.rng.randint(1, 40)}"
        text = f"{self.f_nb(t)} {level:>5} 7 --- [{thread:>16}] {cls:<40} : {msg}"
        if stack:
            text += "\n" + "\n".join(stack)
        self.emit("netbanking.log", t, text)

    def mb(self, t, level, msg, **fields):
        obj = {"time": self.f_iso(t), "level": level, "service": "mobile-bff", "pod": fields.pop("pod", None) or self.rng.choice(self.mb_pods), "msg": msg}
        obj.update({k: v for k, v in fields.items() if v is not None})
        self.emit("mobile.jsonl", t, json.dumps(obj, separators=(",", ":")))

    def ing(self, t, method, path, status, rt, upstream, trace, channel):
        ip = f"10.{self.rng.randint(0, 3)}.{self.rng.randint(0, 255)}.{self.rng.randint(1, 254)}"
        size = self.rng.randint(180, 2400) if status < 400 else self.rng.randint(0, 180)
        text = (f'{ip} - - [{t.strftime("%d/%b/%Y:%H:%M:%S")} +0530] "{method} {path} HTTP/2.0" {status} {size} "-" '
                f'"{self.rng.choice(UA[channel])}" {rt:.3f} upstream={upstream} trace={trace}')
        self.emit("ingress.log", t, text)

    def k8s(self, t, kind, reason, obj, msg):
        self.emit("k8s-events.log", t, f"{self.f_iso(t, ms=False)} {kind:<7} {reason:<22} {obj} {msg}")

    def pg(self, t, app, level, msg, detail=None, pid=None):
        pid = pid or self.rng.randint(40000, 59999)
        user = {"netbanking": "nb_app", "mobile-bff": "mb_app", "batch": "nb_batch"}.get(app, "postgres")
        prefix = f"{self.f_nb(t)} IST [{pid}] user={user},db=corebank,app={app}"
        text = f"{prefix} {level}:  {msg}"
        for d in detail or []:
            text += f"\n{prefix} {d}"
        self.emit("postgres.log", t, text)

    def redis(self, t, mark, msg):
        self.emit("redis.log", t, f"1:M {t.strftime('%d %b %Y %H:%M:%S.')}{t.microsecond // 1000:03d} {mark} {msg}")

    def nat(self, t, level, msg):
        self.emit("nat-gateway.log", t, f"{self.f_iso(t, ms=False)} natgw-prod-1 {level} {msg}")

    # ---- simulation ----------------------------------------------------------------------------------
    def run(self):
        sid = self.s["truth"]["category"]
        self.hook = globals()["S_" + sid]
        self.hook.setup(self)
        t = self.w_start
        minute = 0
        while t < self.w_end:
            self.background(t, minute)
            self.hook.minute(self, t)
            for channel, rate in (("mobile", 13), ("netbanking", 9)):
                for _ in range(rate + self.rng.randint(-3, 3)):
                    self.request(channel, t + timedelta(seconds=self.rng.uniform(0, 60)))
            t += timedelta(minutes=1)
            minute += 1
        self.hook.finish(self)

    def background(self, t, minute):
        heap = self.hook.nb_heap(self, t) if hasattr(self.hook, "nb_heap") else self.rng.randint(780, 900)
        gc = self.rng.randint(18, 60)
        self.nb(t + timedelta(seconds=1), "INFO", "c.b.nb.ops.JvmMonitor", f"heapUsed={heap}MiB heapMax=2048MiB gcPauseMax={gc}ms threads={self.rng.randint(180, 220)}", thread="jvm-monitor")
        self.mb(t + timedelta(seconds=2), "info", "process stats", heapUsedMb=self.rng.randint(160, 210), eventLoopLagMs=self.rng.randint(1, 8))
        mem = self.hook.redis_mem(self, t) if hasattr(self.hook, "redis_mem") else round(self.rng.uniform(2.0, 2.3), 2)
        ev = self.hook.redis_evicted(self, t) if hasattr(self.hook, "redis_evicted") else 0
        self.redis(t + timedelta(seconds=3), "*", f"MEMORY used_memory_human={mem:.2f}G maxmemory_human=4.00G maxmemory_policy=allkeys-lru evicted_keys_delta={ev} connected_clients={self.rng.randint(190, 240)}")
        ports = self.hook.nat_ports(self, t) if hasattr(self.hook, "nat_ports") else self.rng.randint(14000, 22000)
        self.nat(t + timedelta(seconds=4), "INFO", f"metric snat_ports_in_use={ports}/64512 dropped_packets=0 active_connections={ports + self.rng.randint(-500, 500)}")
        if minute % 5 == 0:
            self.pg(t + timedelta(seconds=5), "", "LOG", "checkpoint starting: time", pid=112)
            self.pg(t + timedelta(seconds=35), "", "LOG", f"checkpoint complete: wrote {self.rng.randint(900, 4000)} buffers ({self.rng.uniform(1, 4):.1f}%); write={self.rng.uniform(20, 29):.3f} s", pid=112)
        if minute % 4 == 1:
            self.redis(t + timedelta(seconds=20), "*", "100 changes in 300 seconds. Saving...")
            self.redis(t + timedelta(seconds=21), "*", "Background saving terminated with success")
        if minute % 7 == 3:
            pod = self.rng.choice(self.nb_pods + self.mb_pods)
            self.k8s(t + timedelta(seconds=30), "Normal", "Pulled", f"pod/{pod}", "Container image already present on machine")
        # everyday noise that a real platform has, so every failure mode competes with weak look-alike evidence
        if self.rng.random() < 0.03:
            self.pg(t + timedelta(seconds=self.rng.uniform(0, 59)), "netbanking", "ERROR", "deadlock detected",
                    detail=[f"DETAIL:  Process {self.rng.randint(40000, 59999)} waits for ShareLock on transaction {self.rng.randint(900000, 989999)}.", "HINT:  See server log for query details."])
        if self.rng.random() < 0.05:
            self.pg(t + timedelta(seconds=self.rng.uniform(0, 59)), "netbanking", "LOG",
                    f"duration: {self.rng.uniform(10200, 12500):.3f} ms  statement: SELECT count(*) FROM audit_log WHERE created_at > $1")
        if self.rng.random() < 0.15:
            ts = t + timedelta(seconds=self.rng.uniform(0, 59))
            self.ing(ts, "GET", "/api/v2/accounts/summary", 429, 0.001, "-", self.tag(16, "0123456789abcdef"), "mobile")
        if self.rng.random() < 0.05:
            self.mb(t + timedelta(seconds=self.rng.uniform(0, 59)), "warn", "switch call slow, retrying with same idempotency key",
                    err={"code": "ETIMEDOUT", "message": "connect ETIMEDOUT upi-switch.npci.org.in:443"}, attempt=2, idempotencyKey=self.tag(12))
        if self.rng.random() < 0.25:
            self.pg(t + timedelta(seconds=self.rng.uniform(0, 59)), self.rng.choice(["netbanking", "mobile-bff"]), "LOG",
                    f"duration: {self.rng.uniform(1000, 2400):.3f} ms  statement: SELECT * FROM beneficiaries WHERE customer_id = $1")

    def request(self, channel, t):
        routes = MOBILE_ROUTES if channel == "mobile" else NB_ROUTES
        method, path, journey, _ = self.rng.choices(routes, weights=[r[3] for r in routes])[0]
        r = {"channel": channel, "method": method, "path": path, "journey": journey, "t": t, "trace": self.tag(16, "0123456789abcdef"),
             "ref": self.ref(channel) if journey in MONEY else None, "amount": round(self.rng.uniform(200, 40000), 2) if journey in MONEY else None,
             "status": 200, "ms": self.rng.uniform(*BASE_MS[journey]), "debits": 1 if journey in MONEY else 0, "error": None,
             "pending": False, "reversed": False, "stack": None, "code": None, "upstream_ok": True, "pod": None, "skip_app": False}
        if self.rng.random() < 0.006:
            r.update(status=422, debits=0, error="validation failed: insufficient funds" if r["ref"] else "invalid credentials", code="VALIDATION")
        self.hook.request(self, r)
        self.write_request(r)

    def write_request(self, r):
        t, ch = r["t"], r["channel"]
        done = t + timedelta(milliseconds=r["ms"])
        upstream = ("mobile-bff:3000" if ch == "mobile" else "netbanking:8080") if r["upstream_ok"] else "-"
        self.ing(done, r["method"], r["path"], r["status"], r["ms"] / 1000, upstream, r["trace"], ch)
        if r["skip_app"]:
            return
        if ch == "mobile":
            for i in range(r["debits"]):
                self.mb(t + timedelta(milliseconds=r["ms"] * (0.4 + 0.3 * i)), "info", "debit posted", traceId=r["trace"], txnRef=r["ref"],
                        amount=r["amount"], account="XXXX" + str(self.rng.randint(1000, 9999)), requestId=self.tag(10))
            level = "info" if r["status"] < 400 else "warn" if r["status"] < 500 else "error"
            err = {"code": r["code"], "message": r["error"]} if r["error"] else None
            self.mb(done, level, "request completed" if r["status"] < 400 else "request failed", traceId=r["trace"], txnRef=r["ref"], method=r["method"],
                    route=r["path"], status=r["status"], latencyMs=round(r["ms"]), outcome=("PENDING" if r["pending"] else "SUCCESS" if r["status"] < 400 else "FAILED"),
                    err=err, pod=r["pod"])
        else:
            cls = NB_CLASS[r["journey"]]
            for i in range(r["debits"]):
                self.nb(t + timedelta(milliseconds=r["ms"] * (0.4 + 0.3 * i)), "INFO", "c.b.nb.payments.LedgerService",
                        f"traceId={r['trace']} txnRef={r['ref']} debit posted amount={r['amount']:.2f} acct=XXXX{self.rng.randint(1000, 9999)}")
            ref = f" txnRef={r['ref']}" if r["ref"] else ""
            if r["status"] < 400 or r["status"] == 202:
                self.nb(done, "INFO", cls, f"traceId={r['trace']}{ref} {r['method']} {r['path']} status={r['status']} took={round(r['ms'])}ms"
                        + (" outcome=PENDING" if r["pending"] else ""))
            else:
                self.nb(done, "ERROR" if r["status"] >= 500 else "WARN", cls.replace("Controller", "Service"),
                        f"traceId={r['trace']}{ref} {r['method']} {r['path']} failed status={r['status']} took={round(r['ms'])}ms: {r['error']}", stack=r["stack"])
        if r["ref"]:
            self.truth_refs[r["ref"]] = {"channel": ch, "journey": r["journey"], "time": t.strftime("%H:%M:%S"), "status": r["status"],
                                         "debits": r["debits"], "pending": r["pending"], "amount": r["amount"]}

    def write(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        for src, rows in self.lines.items():
            rows.sort(key=lambda x: x[0])
            (folder / src).write_text("\n".join(text for _, text in rows) + "\n", encoding="utf-8")
        # featured references: transactions a customer might ask about (affected ones first)
        affected = [(r, v) for r, v in self.truth_refs.items() if self.t_start.strftime("%H:%M") <= v["time"][:5] < self.t_end.strftime("%H:%M")
                    and (v["status"] >= 400 and v["status"] != 422 or v["pending"] or v["debits"] > 1) and v["channel"] in self.s["channels"]]
        self.rng.shuffle(affected)
        affected.sort(key=lambda x: x[1]["channel"] != self.s["channels"][-1])   # make sure the second channel is represented
        by_kind = {}
        for r, v in affected:
            kind = "duplicate" if v["debits"] > 1 else "pending" if v["pending"] else "debited_failed" if v["debits"] else "failed"
            by_kind.setdefault(kind, []).append(r)
        featured = []
        for kind in ("duplicate", "pending", "debited_failed", "failed"):
            refs = by_kind.get(kind, [])
            mix = [r for r in refs if r.startswith("TXN-NB")][:1] + [r for r in refs if r.startswith("TXN-MB")][:1]
            featured += mix + [r for r in refs if r not in mix][: max(0, 2 - len(mix))]
        healthy = [r for r, v in self.truth_refs.items() if v["status"] < 400 and not v["pending"] and v["debits"] == 1]
        featured = featured[:4] + healthy[:1]
        bundle = {"id": self.s["id"], "reported": self.s["reported"], "day": DEMO_DAY,
                  "window": {"start": self.w_start.isoformat(), "end": self.w_end.isoformat()}, "sources": SOURCES,
                  "featured_refs": [{"ref": r, **{k: self.truth_refs[r][k] for k in ("channel", "journey", "time")}} for r in featured]}
        truth = {**self.s["truth"], "id": self.s["id"], "start": self.t_start.isoformat(), "end": self.t_end.isoformat(),
                 "channels": self.s["channels"], "journeys": self.s["journeys"], "refs": {r: self.truth_refs[r] for r in featured}}
        (folder / "bundle.json").write_text(json.dumps(bundle, indent=1), encoding="utf-8")
        (folder / "truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
        return sum(len(v) for v in self.lines.values())


# ------------------------------------------------------------------------------------------------
# Java stack traces (multi-line) used by Netbanking
def stack(exc, msg, frames, cause=None):
    out = [f"{exc}: {msg}"] + [f"\tat {f}" for f in frames]
    if cause:
        out += [f"Caused by: {cause[0]}: {cause[1]}"] + [f"\tat {f}" for f in cause[2]] + [f"\t... {len(frames) + 20} common frames omitted"]
    else:
        out.append(f"\t... {len(frames) + 38} more")
    return out


TRANSFER_FRAMES = ["com.bank.nb.payments.LedgerRepository.debit(LedgerRepository.java:88)", "com.bank.nb.payments.LedgerService.post(LedgerService.java:142)",
                   "com.bank.nb.transfer.TransferService.execute(TransferService.java:97)", "com.bank.nb.transfer.TransferController.transfer(TransferController.java:54)"]


class Base:
    @staticmethod
    def setup(w):
        pass

    @staticmethod
    def minute(w, t):
        pass

    @staticmethod
    def request(w, r):
        pass

    @staticmethod
    def finish(w):
        pass


def fail(r, status, error, code=None, ms=None, debit=False, stack_=None, pending=False):
    r.update(status=status, error=error, code=code, debits=1 if (debit and r["debits"]) else 0, stack=stack_, pending=pending)
    if ms:
        r["ms"] = ms


class S_heavy_db_query(Base):
    @staticmethod
    def setup(w):
        w.export_pid = 48211

    @staticmethod
    def minute(w, t):
        x = w.intensity(t)
        if x:
            for _ in range(3):
                ts = t + timedelta(seconds=w.rng.uniform(0, 59))
                w.pg(ts, "netbanking", "LOG", f"duration: {w.rng.uniform(31000, 48000):.3f} ms  statement: SELECT t.* FROM txn_history t WHERE t.account_id = ANY($1) "
                     "AND t.narration ILIKE $2 ORDER BY t.posted_at DESC", pid=w.export_pid)
                w.pg(ts, "netbanking", "LOG", f'temporary file: path "base/pgsql_tmp/pgsql_tmp{w.export_pid}.{w.rng.randint(1, 99)}", size {w.rng.randint(800, 2100) * 1048576}', pid=w.export_pid)
            if w.rng.random() < 0.5:   # long scans also hold locks that transfers queue behind
                w.pg(t + timedelta(seconds=w.rng.uniform(0, 59)), "mobile-bff", "LOG", f"process {w.rng.randint(40000, 59999)} still waiting for RowExclusiveLock on relation accounts after {w.rng.uniform(1000, 2500):.3f} ms")
        if t == w.t_end - timedelta(minutes=1):
            w.pg(t + timedelta(seconds=40), "netbanking", "FATAL", "terminating connection due to administrator command", pid=w.export_pid)
            w.nb(t + timedelta(seconds=45), "INFO", "c.b.nb.config.FeatureFlags", "flag statement.export.enabled changed true -> false by ops", thread="flag-watcher")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if r["journey"] == "Statement" and r["channel"] == "netbanking" and x:
            r["ms"] = w.rng.uniform(25000, 45000)
            return
        y = w.symptom(r["t"])
        if r["journey"] in MONEY | {"Accounts", "Login"} and y and w.rng.random() < 0.55 * y:
            app = "mobile-bff" if r["channel"] == "mobile" else "netbanking"
            w.pg(r["t"] + timedelta(seconds=30), app, "ERROR", "canceling statement due to statement timeout",
                 detail=["STATEMENT:  UPDATE accounts SET available_balance = available_balance - $1 WHERE account_id = $2"])
            debit = r["journey"] in ("UPI",) and w.rng.random() < 0.3
            if r["channel"] == "mobile":
                fail(r, 504, "payments-core: query timeout after 30000ms", "ETIMEDOUT", ms=30000 + w.rng.uniform(0, 400), debit=debit)
            else:
                fail(r, 500, "could not execute statement; SQL [n/a]; query timeout", ms=30000 + w.rng.uniform(0, 400), debit=debit,
                     stack_=stack("org.springframework.dao.QueryTimeoutException", "PreparedStatementCallback; SQL [UPDATE accounts SET ...]; ERROR: canceling statement due to statement timeout",
                                  TRANSFER_FRAMES, ("org.postgresql.util.PSQLException", "ERROR: canceling statement due to statement timeout",
                                                    ["org.postgresql.core.v3.QueryExecutorImpl.receiveErrorResponse(QueryExecutorImpl.java:2725)"])))
            if r["journey"] not in MONEY:
                r["debits"] = 0
        elif y and r["journey"] in MONEY:
            r["ms"] *= 1 + 8 * y


class S_db_lock_contention(Base):
    @staticmethod
    def minute(w, t):
        if t == w.t_start:
            w.nb(t + timedelta(seconds=2), "INFO", "c.b.nb.batch.InterestPostingJob", "run started batchSize=ALL accounts=1204332 commitEvery=END", thread="scheduling-1")
        x = w.intensity(t)
        if x:
            for _ in range(int(6 * x)):
                ts = t + timedelta(seconds=w.rng.uniform(0, 59))
                w.pg(ts, w.rng.choice(["netbanking", "mobile-bff"]), "LOG", f"process {w.rng.randint(40000, 59999)} still waiting for ShareLock on transaction {w.rng.randint(990000, 999999)} after {w.rng.uniform(1000, 3000):.3f} ms",
                     detail=[f"DETAIL:  Process holding the lock: 51877. Wait queue: {w.rng.randint(4, 40)}.", "STATEMENT:  UPDATE accounts SET available_balance = available_balance - $1 WHERE account_id = $2"])
            for _ in range(int(2 * x)):
                ts = t + timedelta(seconds=w.rng.uniform(0, 59))
                w.pg(ts, w.rng.choice(["netbanking", "mobile-bff"]), "ERROR", "deadlock detected",
                     detail=[f"DETAIL:  Process {w.rng.randint(40000, 59999)} waits for ShareLock on transaction {w.rng.randint(990000, 999999)}; blocked by process 51877.",
                             "Process 51877 waits for ShareLock on transaction 998812; blocked by process 51877.", "HINT:  See server log for query details."])
        if t == w.t_end - timedelta(minutes=1):
            w.nb(t + timedelta(seconds=30), "WARN", "c.b.nb.batch.InterestPostingJob", "run paused by operator after 418220 accounts; locks released", thread="scheduling-1")

    @staticmethod
    def request(w, r):
        y = w.symptom(r["t"], lag=1)
        if r["journey"] in MONEY - {"Card payment", "Bill payment"} and y and w.rng.random() < 0.6 * y:
            if r["channel"] == "mobile":
                code = w.rng.choice(["40P01", "55P03"])
                fail(r, 500, "deadlock detected" if code == "40P01" else "lock_not_available: could not obtain lock on row in relation accounts", code, ms=w.rng.uniform(3000, 9000))
            else:
                fail(r, 500, "could not obtain lock; deadlock detected", ms=w.rng.uniform(3000, 9000),
                     stack_=stack("org.springframework.dao.CannotAcquireLockException", "PreparedStatementCallback; ERROR: deadlock detected", TRANSFER_FRAMES,
                                  ("org.postgresql.util.PSQLException", "ERROR: deadlock detected", ["org.postgresql.core.v3.QueryExecutorImpl.receiveErrorResponse(QueryExecutorImpl.java:2725)"])))


class S_memory_leak(Base):
    @staticmethod
    def nb_heap(w, t):
        grow = (t - (w.t_start - timedelta(minutes=10))).total_seconds() / 60
        if t < w.t_start - timedelta(minutes=10) or t >= w.t_end:
            return w.rng.randint(780, 900)
        return min(2040, int(900 + grow * 75 + w.rng.randint(-20, 20)))

    @staticmethod
    def minute(w, t):
        x = w.intensity(t)
        if x:
            w.nb(t + timedelta(seconds=10), "WARN", "c.b.nb.ops.JvmMonitor", f"GC pause (G1 Full GC) {w.rng.randint(1800, 4800)}ms heapUsed={w.rng.randint(1960, 2040)}MiB/2048MiB", thread="jvm-monitor")
        minute = int((t - w.t_start).total_seconds() // 60)
        if x and minute in (5, 11, 17, 23):
            pod = w.nb_pods[minute % 3]
            w.nb(t + timedelta(seconds=20), "ERROR", "o.a.c.c.C.[.[.[/].[dispatcherServlet]", "Servlet.service() threw exception",
                 stack=stack("java.lang.OutOfMemoryError", "Java heap space", ["java.base/java.util.HashMap.resize(HashMap.java:702)",
                             "com.bank.nb.session.SessionAttributeCache.put(SessionAttributeCache.java:61)", "com.bank.nb.session.SessionFilter.doFilter(SessionFilter.java:44)"]))
            w.k8s(t + timedelta(seconds=24), "Warning", "OOMKilled", f"pod/{pod}", "container netbanking exceeded memory limit 2Gi (restartCount=" + str(minute // 6 + 1) + ")")
            if minute >= 11:
                w.k8s(t + timedelta(seconds=40), "Warning", "BackOff", f"pod/{pod}", "Back-off restarting failed container netbanking")
        if x and minute >= 6 and minute % 3 == 0:
            node = f"aks-pool1-0{w.rng.randint(2, 4)}"
            w.k8s(t + timedelta(seconds=26), "Warning", "NodeHasInsufficientMemory", f"node/{node}", "Node status is now: MemoryPressure")
            mp = w.rng.choice(w.mb_pods)
            w.k8s(t + timedelta(seconds=31), "Warning", "Evicted", f"pod/{mp}", f"The node was low on resource: memory. Container mobile-bff was using 410Mi, request is 256Mi.")
            w.mb(t + timedelta(seconds=31), "warn", "SIGTERM received, draining connections", pod=mp)
        if t == w.t_end - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=40), "Normal", "Killing", f"deployment/netbanking", "rolling restart by ops; heap dump saved to /dumps/nb-heap.hprof")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if r["channel"] == "netbanking" and x:
            if w.rng.random() < 0.35 * x:
                fail(r, 503, "Service Unavailable (pod restarting)", ms=w.rng.uniform(2000, 6000))
                r["upstream_ok"] = w.rng.random() < 0.5
                r["skip_app"] = not r["upstream_ok"]
            else:
                r["ms"] += w.rng.uniform(1500, 4800)
        y = w.symptom(r["t"], lag=7)
        if r["channel"] == "mobile" and y and w.rng.random() < 0.45 * y:
            fail(r, 503, "no healthy upstream", ms=w.rng.uniform(5, 40))
            r["upstream_ok"], r["skip_app"] = False, True


class S_pod_crashloop(Base):
    @staticmethod
    def minute(w, t):
        if t == w.t_start:
            w.k8s(t + timedelta(seconds=1), "Normal", "ScalingReplicaSet", "deployment/mobile-bff", "Scaled up replica set mobile-bff-7b44f to 4 (image mobile-bff:4.13.0)")
        x = w.intensity(t)
        if x:
            pod = f"mobile-bff-7b44f-{w.tag(5)}"
            ts = t + timedelta(seconds=w.rng.uniform(5, 40))
            w.emit("mobile.jsonl", ts, "<--- Last few GCs --->")
            w.emit("mobile.jsonl", ts, f"[1:0x6a3b2c0]    {w.rng.randint(9000, 12000)} ms: Mark-Compact 507.9 (519.3) -> 507.1 (520.0) MB, 801.42 / 0.00 ms  allocation failure")
            w.emit("mobile.jsonl", ts, "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory")
            w.k8s(ts + timedelta(seconds=1), "Warning", "OOMKilled", f"pod/{pod}", "container mobile-bff exceeded memory limit 512Mi")
            w.k8s(ts + timedelta(seconds=9), "Warning", "BackOff", f"pod/{pod}", "Back-off restarting failed container mobile-bff (CrashLoopBackOff)")
        if t == w.t_end - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=30), "Normal", "DeploymentRollback", "deployment/mobile-bff", "Rolled back deployment mobile-bff to revision 41 (image mobile-bff:4.12.3)")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if r["channel"] == "mobile" and x and w.rng.random() < 0.85 * x:
            fail(r, w.rng.choice([502, 503]), "upstream connect error or disconnect/reset before headers", ms=w.rng.uniform(3, 60))
            r["upstream_ok"], r["skip_app"] = False, True


class S_cache_eviction(Base):
    @staticmethod
    def redis_mem(w, t):
        lead = (t - (w.t_start - timedelta(minutes=10))).total_seconds() / 60
        if t < w.t_start - timedelta(minutes=10) or t >= w.t_end:
            return round(w.rng.uniform(2.0, 2.3), 2)
        return round(min(4.0, 2.2 + lead * 0.19), 2)

    @staticmethod
    def redis_evicted(w, t):
        return int(w.rng.randint(1200, 2600) * w.intensity(t))

    @staticmethod
    def minute(w, t):
        if w.t_start - timedelta(minutes=10) <= t < w.t_end:
            for _ in range(4):
                w.nb(t + timedelta(seconds=w.rng.uniform(0, 59)), "INFO", "c.b.nb.statement.StatementCache", f"cached statement pdf key=stmtcache:{w.tag(8)} sizeKb={w.rng.randint(900, 2100)} ttl=86400s")
        x = w.intensity(t)
        if x:
            w.redis(t + timedelta(seconds=15), "#", f"WARNING maxmemory reached (4.00G), evicting keys with policy allkeys-lru: evicted {w.rng.randint(900, 2400)} keys in last 60s (sess:*, otp:*, stmtcache:*)")
        if t == w.t_end - timedelta(minutes=1):
            w.redis(t + timedelta(seconds=40), "*", "DEL pattern stmtcache:* removed 2104 keys; CONFIG SET maxmemory 6gb by ops")

    @staticmethod
    def request(w, r):
        y = w.symptom(r["t"], lag=1)
        if not y:
            return
        if r["journey"] in ("Login", "OTP", "Accounts") or (r["journey"] in MONEY and w.rng.random() < 0.5):
            if w.rng.random() < 0.55 * y:
                if r["journey"] == "OTP" or r["journey"] in MONEY:
                    if r["channel"] == "mobile":
                        fail(r, 400, "OTP not found or expired (redis key otp:* missing)", "OTP_NOT_FOUND", ms=w.rng.uniform(40, 140))
                    else:
                        fail(r, 400, "OTP verification failed: key not found in cache", ms=w.rng.uniform(40, 140))
                else:
                    if r["channel"] == "mobile":
                        fail(r, 401, "session not found in redis (sess:* missing)", "SESSION_NOT_FOUND", ms=w.rng.uniform(20, 90))
                    else:
                        fail(r, 401, "HTTP session expired: attribute store returned null", ms=w.rng.uniform(20, 90))


class S_nat_port_exhaustion(Base):
    @staticmethod
    def nat_ports(w, t):
        lead = (t - (w.t_start - timedelta(minutes=8))).total_seconds() / 60
        if t < w.t_start - timedelta(minutes=8) or t >= w.t_end:
            return w.rng.randint(14000, 22000)
        return min(64512, int(30000 + lead * 4400))

    @staticmethod
    def minute(w, t):
        x = w.intensity(t)
        if x:
            for dest in ("upi-switch.npci.org.in:443", "imps-switch.bank.internal:443"):
                w.nat(t + timedelta(seconds=w.rng.uniform(5, 50)), "ERROR", f"SNAT port allocation failed dest={dest} in_use=64512/64512 dropped_connections={int(w.rng.randint(600, 1900) * x)}")
        if t == w.t_end - timedelta(minutes=1):
            w.nat(t + timedelta(seconds=30), "INFO", "public IP pool updated: 1 -> 4 addresses (258048 SNAT ports) by ops")

    @staticmethod
    def request(w, r):
        y = w.symptom(r["t"], lag=1)
        if r["journey"] in ("UPI", "IMPS") and y and w.rng.random() < 0.6 * y:
            dest = SWITCH[r["journey"]]
            if r["channel"] == "mobile":
                r.update(status=202, pending=True, ms=w.rng.uniform(15000, 20000), code="ETIMEDOUT",
                         error=f"connect ETIMEDOUT {dest}: payment status unknown, marked PENDING")
            else:
                r.update(status=202, pending=True, ms=w.rng.uniform(15000, 20000))
                w.nb(r["t"] + timedelta(milliseconds=r["ms"] - 5), "ERROR", "c.b.nb.payments.SwitchClient",
                     f"traceId={r['trace']} txnRef={r['ref']} switch call failed, payment marked PENDING",
                     stack=stack("org.apache.http.conn.ConnectTimeoutException", f"Connect to {dest} failed: connect timed out",
                                 ["org.apache.http.impl.conn.DefaultHttpClientConnectionOperator.connect(DefaultHttpClientConnectionOperator.java:151)",
                                  "com.bank.nb.payments.SwitchClient.send(SwitchClient.java:73)", "com.bank.nb.payments.LedgerService.post(LedgerService.java:150)"]))
            w.pending_refs.append(r["ref"])

    @staticmethod
    def setup(w):
        w.pending_refs = []

    @staticmethod
    def finish(w):
        t = w.t_end + timedelta(minutes=6)
        w.nb(t, "INFO", "c.b.nb.recon.ReconciliationJob", f"pending switch payments={len(w.pending_refs)}; reversal initiated for all, expected credit T+1", thread="recon-1")
        for i, ref in enumerate(w.pending_refs):
            w.nb(t + timedelta(milliseconds=50 * (i + 1)), "INFO", "c.b.nb.recon.ReconciliationJob", f"txnRef={ref} no switch confirmation; reversal initiated (expected credit T+1)", thread="recon-1")


class S_ingress_rate_limit(Base):
    @staticmethod
    def minute(w, t):
        if t == w.t_start - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=50), "Normal", "UPDATE", "configmap/ingress-nginx-controller", "ConfigMap ingress-nginx/ingress-nginx-controller updated: limit-rps 50 -> 5, limit-burst-multiplier 5 -> 1")
            w.k8s(t + timedelta(seconds=52), "Normal", "RELOAD", "pod/ingress-nginx-controller-6c9f7", "NGINX reload triggered due to a change in configuration")
        if t == w.t_end - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=40), "Normal", "UPDATE", "configmap/ingress-nginx-controller", "ConfigMap ingress-nginx/ingress-nginx-controller updated: limit-rps 5 -> 50 (revert)")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if x and w.rng.random() < 0.55 * x:
            status = 429 if w.rng.random() < 0.8 else 503
            fail(r, status, "limiting requests", ms=w.rng.uniform(1, 4))
            r["upstream_ok"], r["skip_app"] = False, True
            if w.rng.random() < 0.3:
                w.emit("ingress.log", r["t"], f'{r["t"].strftime("%Y/%m/%d %H:%M:%S")} [error] 31#31: *{w.rng.randint(80000, 99999)} limiting requests, excess: '
                       f'{w.rng.uniform(5, 9):.3f} by zone "per_client", client: 10.{w.rng.randint(0, 3)}.{w.rng.randint(0, 255)}.{w.rng.randint(1, 254)}, request: "{r["method"]} {r["path"]} HTTP/2.0"')


class S_db_connection_pool_exhaustion(Base):
    @staticmethod
    def minute(w, t):
        if t == w.t_start - timedelta(minutes=9):
            w.k8s(t, "Normal", "ScalingReplicaSet", "deployment/netbanking", "Scaled up replica set netbanking-84c1d to 3 (image netbanking:3.8.1)")
        if w.t_start - timedelta(minutes=8) <= t < w.t_end:
            for _ in range(2):
                w.nb(t + timedelta(seconds=w.rng.uniform(0, 59)), "WARN", "com.zaxxer.hikari.pool.ProxyLeakTask",
                     f"Connection leak detection triggered for org.postgresql.jdbc.PgConnection@{w.tag(6, '0123456789abcdef')} on thread nio-8080-exec-{w.rng.randint(1, 40)}, stack trace follows",
                     thread="HikariPool-1 housekeeper", stack=stack("java.lang.Exception", "Apparent connection leak detected",
                                                                    ["com.bank.nb.statement.StatementService.export(StatementService.java:142)",
                                                                     "com.bank.nb.statement.StatementController.export(StatementController.java:38)"]))
        x = w.intensity(t)
        if x and w.rng.random() < 0.3:   # statement export queries slow down while they hold connections
            w.pg(t + timedelta(seconds=w.rng.uniform(0, 59)), "netbanking", "LOG", f"duration: {w.rng.uniform(10500, 16000):.3f} ms  statement: SELECT * FROM txn_history WHERE account_id = $1 ORDER BY posted_at")
        if x:
            for _ in range(int(5 * x)):
                app = w.rng.choice(["mobile-bff", "mobile-bff", "netbanking"])
                w.pg(t + timedelta(seconds=w.rng.uniform(0, 59)), app, "FATAL", w.rng.choice(["sorry, too many clients already",
                     "remaining connection slots are reserved for non-replication superuser connections"]))
        if t == w.t_end - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=30), "Normal", "Killing", "deployment/netbanking", "rolling restart by ops to release leaked connections")

    @staticmethod
    def request(w, r):
        y = w.symptom(r["t"], lag=0)
        if y and r["journey"] in MONEY | {"Login", "Accounts", "Statement"} and w.rng.random() < 0.55 * y:
            if r["channel"] == "mobile":
                fail(r, 503, "sorry, too many clients already", "53300", ms=w.rng.uniform(50, 400))
            else:
                fail(r, 500, "Unable to acquire JDBC Connection", ms=30000 + w.rng.uniform(0, 100),
                     stack_=stack("org.springframework.jdbc.CannotGetJdbcConnectionException", "Failed to obtain JDBC Connection",
                                  TRANSFER_FRAMES[:2], ("java.sql.SQLTransientConnectionException", "HikariPool-1 - Connection is not available, request timed out after 30000ms.",
                                                         ["com.zaxxer.hikari.pool.HikariPool.createTimeoutException(HikariPool.java:696)"])))


class S_tls_certificate_expiry(Base):
    @staticmethod
    def minute(w, t):
        if t == w.t_end - timedelta(minutes=1):
            w.k8s(t + timedelta(seconds=20), "Normal", "Updated", "secret/card-switch-mtls", "Secret payments/card-switch-mtls updated (new client certificate, NotAfter 2027-11-20)")
            w.k8s(t + timedelta(seconds=35), "Normal", "Killing", "deployment/netbanking", "rolling restart to load the new certificate")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if x and r["journey"] in ("Card payment", "Bill payment"):
            expiry = w.t_start.strftime("%a %b %d %H:%M:00 IST %Y")
            if r["channel"] == "mobile":
                fail(r, 502, "certificate has expired (card-switch.bank.internal:443)", "CERT_HAS_EXPIRED", ms=w.rng.uniform(30, 120))
            else:
                fail(r, 502, "card switch unreachable: TLS handshake failed", ms=w.rng.uniform(30, 120),
                     stack_=stack("javax.net.ssl.SSLHandshakeException", "PKIX path validation failed: java.security.cert.CertPathValidatorException: validity check failed",
                                  ["java.base/sun.security.ssl.Alert.createSSLException(Alert.java:131)", "com.bank.nb.payments.CardSwitchClient.authorize(CardSwitchClient.java:58)"],
                                  ("java.security.cert.CertificateExpiredException", f"NotAfter: {expiry}", ["java.base/sun.security.x509.CertificateValidity.valid(CertificateValidity.java:277)"])))


class S_duplicate_debit_retry(Base):
    @staticmethod
    def setup(w):
        w.dupes = []

    @staticmethod
    def minute(w, t):
        if w.intensity(t) and w.rng.random() < 0.6:   # the slow core: some ledger queries cross 10 s
            w.pg(t + timedelta(seconds=w.rng.uniform(0, 59)), "mobile-bff", "LOG", f"duration: {w.rng.uniform(10100, 13000):.3f} ms  statement: INSERT INTO ledger_entries (txn_ref, account_id, amount, kind) VALUES ($1, $2, $3, 'DEBIT')")

    @staticmethod
    def request(w, r):
        x = w.intensity(r["t"])
        if x and r["journey"] in MONEY:
            r["ms"] = w.rng.uniform(9000, 14000)
            if r["channel"] == "mobile" and r["ms"] > 10000 and r["journey"] in ("UPI", "IMPS"):
                r["debits"] = 2
                w.mb(r["t"] + timedelta(milliseconds=10000), "warn", "upstream timeout after 10000ms, retrying", traceId=r["trace"], txnRef=r["ref"],
                     route=r["path"], attempt=2, requestId=w.tag(10), idempotencyKey=None)
                r["ms"] += w.rng.uniform(800, 2500)
                w.dupes.append(r["ref"])

    @staticmethod
    def finish(w):
        t = w.t_end + timedelta(minutes=4)
        w.nb(t, "INFO", "c.b.nb.recon.ReconciliationJob", f"duplicate debits found={len(w.dupes)} (same txnRef posted twice); reversing duplicates", thread="recon-1")
        for i, ref in enumerate(w.dupes):
            w.nb(t + timedelta(milliseconds=40 * (i + 1)), "INFO", "c.b.nb.recon.ReconciliationJob", f"txnRef={ref} duplicate debit detected count=2; reversal posted for second debit", thread="recon-1")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    total = 0
    for s in SCENARIOS:
        w = Writer(s)
        w.run()
        n = w.write(OUT / s["id"])
        total += n
        print(f"{s['id']}  {n:6d} log events")
    (OUT / "README.md").write_text("Synthetic logs for the incident-RCA scenarios. Regenerate with `python -m helpdesk.incidents.generate`.\n"
                                   "`truth.json` in each folder is the evaluation answer key; the RCA engine never reads it.\n", encoding="utf-8")
    print("total", total)


if __name__ == "__main__":
    main()
