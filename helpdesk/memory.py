"""Persistent conversation state (SQLite): turns per session, a rolling summary, and handovers to a human support agent.
State survives page reloads and server restarts, so follow-ups like "what if it never arrives?" work."""
import json
import os
import sqlite3
import time
import uuid
from threading import Lock

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (id INTEGER PRIMARY KEY, session TEXT, ts REAL, question TEXT, answer TEXT,
    intent TEXT, guides TEXT, trace_id TEXT);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session);
CREATE TABLE IF NOT EXISTS handoffs (id TEXT PRIMARY KEY, session TEXT, ts REAL, reason TEXT, summary TEXT,
    customer TEXT, incident TEXT, status TEXT, updated_ts REAL);
CREATE TABLE IF NOT EXISTS handoff_messages (id INTEGER PRIMARY KEY, handoff TEXT, ts REAL, sender TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS logins (user_id TEXT PRIMARY KEY, name TEXT, role TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, ts REAL, session TEXT, user_id TEXT, user_name TEXT, role TEXT,
    login_ts REAL, question TEXT, resolution TEXT, handoff TEXT, trace_id TEXT);
"""


class Memory:
    def __init__(self, path):
        self.lock = Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {row[1] for row in self.db.execute("PRAGMA table_info(handoffs)")}
        if "agent" not in cols:   # databases made before engineers accepted chats
            self.db.execute("ALTER TABLE handoffs ADD COLUMN agent TEXT DEFAULT ''")
            self.db.commit()
        # Support engineers on duty, kept in memory: {user id: (name, last seen, available)}. The web server turns on
        # require_presence, so a chat is handed over only while an engineer is signed in and available. Offline evaluation
        # runs (no console open) leave it off and assume staff are on duty.
        self.agents = {}
        self.require_presence = False

    PRESENCE_TTL = 45   # seconds without a heartbeat before an engineer counts as offline
    # A chat request nobody accepts within this many seconds is cancelled, and so is one left waiting
    # when no engineer is on duty any more (signed out, set to Away, or console closed).
    ACCEPT_TIMEOUT = float(os.getenv("HANDOFF_ACCEPT_SECONDS", "180"))
    CANCELLED_NOTE = "No support engineer accepted this chat in time, so the request was cancelled."

    def agent_seen(self, user_id, name, available=True):
        with self.lock:
            self.agents[user_id] = (name, time.time(), bool(available))

    def agents_on_duty(self):
        """Names of engineers whose console is open and set to available."""
        now = time.time()
        with self.lock:
            return [n for n, seen, ok in self.agents.values() if ok and now - seen <= self.PRESENCE_TTL]

    def agent_available(self):
        return not self.require_presence or bool(self.agents_on_duty())

    def expire_handoffs(self):
        """Cancel chat requests still waiting for an engineer after ACCEPT_TIMEOUT, or with nobody on duty to accept them.
        Only on the website (require_presence); offline evaluation assumes staff are on duty. Returns the cancelled ids."""
        if not self.require_presence:
            return []
        now, nobody = time.time(), not self.agents_on_duty()
        with self.lock:
            rows = self.db.execute("SELECT id, ts, session FROM handoffs WHERE status='waiting_for_agent' AND (agent IS NULL OR agent='')").fetchall()
            expired = [r for r in rows if nobody or now - r["ts"] > self.ACCEPT_TIMEOUT]
            gone = [r["id"] for r in expired]
            for hid in gone:
                self.db.execute("UPDATE handoffs SET status='cancelled', updated_ts=? WHERE id=?", (now, hid))
                self.db.execute("INSERT INTO handoff_messages(handoff, ts, sender, text) VALUES (?,?,?,?)", (hid, now, "system", self.CANCELLED_NOTE))
                self.db.execute("UPDATE audit SET resolution=? WHERE handoff=?", ("Hand-over cancelled: no engineer accepted", hid))
            if gone:
                self.db.commit()
        from .errorlog import log_error

        for r in expired:
            log_error("handoff_cancelled", f"{r['id']}: " + ("no engineer on duty" if nobody else f"not accepted within {self.ACCEPT_TIMEOUT:g}s"),
                      source="handoff", session=r["session"])
        return gone

    def add_turn(self, session, question, answer, intent, guides, trace_id):
        with self.lock:
            self.db.execute("INSERT INTO turns(session, ts, question, answer, intent, guides, trace_id) VALUES (?,?,?,?,?,?,?)",
                            (session, time.time(), question, answer, intent, json.dumps(guides), trace_id))
            self.db.commit()

    def history(self, session, limit=6):
        with self.lock:
            rows = self.db.execute("SELECT * FROM turns WHERE session=? ORDER BY id DESC LIMIT ?", (session, limit)).fetchall()
        return [dict(r) | {"guides": json.loads(r["guides"] or "[]")} for r in reversed(rows)]

    def context(self, session):
        """Compact state passed to the planner: last answered question and the guides it used."""
        turns = self.history(session, 3)
        last = next((t for t in reversed(turns) if t["intent"] in ("answer", "escalate") and t["guides"]), None)
        return {"turns": [{"q": t["question"], "intent": t["intent"], "guides": t["guides"]} for t in turns],
                "last_question": last["question"] if last else "", "last_guides": last["guides"] if last else []}

    def clear(self, session):
        with self.lock:
            self.db.execute("DELETE FROM turns WHERE session=?", (session,))
            self.db.commit()

    # ---- human-in-the-loop: hand the conversation to a support agent ---------------------------------
    def create_handoff(self, session, reason, summary, customer=None, incident=""):
        """One open handover per session: a second request in the same chat joins the open one."""
        with self.lock:
            row = self.db.execute("SELECT * FROM handoffs WHERE session=? AND status NOT IN ('resolved','cancelled') ORDER BY ts DESC LIMIT 1", (session,)).fetchone()
            if row:
                return dict(row)
            h = {"id": "HO-" + uuid.uuid4().hex[:6].upper(), "session": session, "ts": time.time(), "reason": reason,
                 "summary": summary, "customer": customer or "", "incident": incident or "", "status": "waiting_for_agent", "updated_ts": time.time()}
            self.db.execute("INSERT INTO handoffs(id, session, ts, reason, summary, customer, incident, status, updated_ts) VALUES (?,?,?,?,?,?,?,?,?)",
                            tuple(h[k] for k in ("id", "session", "ts", "reason", "summary", "customer", "incident", "status", "updated_ts")))
            self.db.commit()
        return h

    def handoff(self, handoff_id):
        self.expire_handoffs()
        with self.lock:
            row = self.db.execute("SELECT * FROM handoffs WHERE id=?", (handoff_id,)).fetchone()
        return dict(row) if row else None

    def handoffs(self, session=None, open_only=False):
        self.expire_handoffs()
        q = "SELECT * FROM handoffs WHERE 1=1" + (" AND session=?" if session else "") + (" AND status NOT IN ('resolved','cancelled')" if open_only else "")
        with self.lock:
            rows = self.db.execute(q + " ORDER BY ts DESC LIMIT 50", (session,) if session else ()).fetchall()
        return [dict(r) for r in rows]

    def add_handoff_message(self, handoff_id, sender, text, status=None):
        with self.lock:
            now = time.time()
            self.db.execute("INSERT INTO handoff_messages(handoff, ts, sender, text) VALUES (?,?,?,?)", (handoff_id, now, sender, text))
            if status:
                self.db.execute("UPDATE handoffs SET status=?, updated_ts=? WHERE id=?", (status, now, handoff_id))
            self.db.commit()

    # ---- audit trail: who signed in when, what they asked, and how it ended ------------------------------
    def record_login(self, user_id, name, role):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO logins(user_id, name, role, ts) VALUES (?,?,?,?)", (user_id, name, role, time.time()))
            self.db.commit()

    def add_audit(self, session, user, role, question, resolution, handoff_id="", trace_id=""):
        """One row per question. `user` is the signed-in user dict, or None for a visitor."""
        uid, name = (user or {}).get("id", ""), (user or {}).get("name", "")
        with self.lock:
            row = self.db.execute("SELECT ts FROM logins WHERE user_id=?", (uid,)).fetchone() if uid else None
            self.db.execute("INSERT INTO audit(ts, session, user_id, user_name, role, login_ts, question, resolution, handoff, trace_id) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)", (time.time(), session, uid, name, role, row["ts"] if row else None,
                                                            question, resolution, handoff_id or "", trace_id or ""))
            self.db.commit()

    def audit(self, limit=200, live=False):
        """Newest first. With live=True a hand-over shows its current state: waiting, with which engineer, or resolved by
        whom (what the admin Audit log page and the audit report show); a visitor's empty name reads "Visitor"."""
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
        if live:
            for r in rows:
                h = self.handoff(r["handoff"]) if r["handoff"] else None
                if h:
                    who = h.get("agent") or ""
                    if h["status"] == "resolved":
                        r["resolution"] = f"Resolved by {who}" if who else "Resolved"
                    elif h["status"] != "cancelled":
                        r["resolution"] = f"With engineer {who}" if who else "Waiting for an engineer"
                r["user_name"] = r["user_name"] or "Visitor"
        return rows

    def logins(self):
        """Latest sign-in per user (a new sign-in replaces the previous one)."""
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM logins ORDER BY ts DESC").fetchall()]

    def accept_handoff(self, handoff_id, agent_name):
        """An engineer takes the chat: the first one to accept owns it."""
        with self.lock:
            now = time.time()
            self.db.execute("UPDATE handoffs SET agent=?, status=CASE WHEN status='waiting_for_agent' THEN 'accepted' ELSE status END, "
                            "updated_ts=? WHERE id=? AND (agent IS NULL OR agent='')", (agent_name, now, handoff_id))
            self.db.commit()

    def set_handoff_status(self, handoff_id, status):
        with self.lock:
            self.db.execute("UPDATE handoffs SET status=?, updated_ts=? WHERE id=?", (status, time.time(), handoff_id))
            self.db.commit()

    def handoff_messages(self, handoff_id, after=0):
        with self.lock:
            rows = self.db.execute("SELECT * FROM handoff_messages WHERE handoff=? AND id>? ORDER BY id", (handoff_id, after)).fetchall()
        return [dict(r) for r in rows]
