"""Audit report: who signed in, when, what they asked and how each question ended, from the app's audit trail.

    python -m eval.audit_report            # writes deliverables/final/audit_report.md (+ .docx and .pdf)

Run it on the machine where the app ran (the Codespace), after the demo or a test session: the rows come from
that machine's .state/memory.db, the same data as the admin Audit log page. With no recorded questions it still
writes the report and says so.
"""
from collections import Counter, defaultdict
import datetime
from pathlib import Path

from eval.export_docs import to_word_and_pdf
from helpdesk.safety import redact

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deliverables" / "final"
ROLES = {"customer": "Customer", "engineer": "Support engineer", "admin": "Admin", "visitor": "Visitor (not signed in)"}


def table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
                     + ["| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |" for r in rows])


def when(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%d %b %Y %H:%M") if ts else "–"


def outcome(resolution):
    """Group the live resolution text into a handful of outcomes for the summary tables."""
    r = resolution or "Unknown"
    if r.startswith("Hand-over cancelled"):
        return "Hand-over cancelled"
    if r.startswith(("Resolved by", "With engineer", "Waiting for an engineer", "Handed to an engineer")) or r == "Resolved":
        return "Handed to an engineer"
    return r


def memory():
    from helpdesk.config import settings
    from helpdesk.memory import Memory

    return Memory(settings.state_dir / "memory.db")


def build(out_dir=OUT, mem=None, limit=100):
    mem = mem or memory()
    rows = mem.audit(100000, live=True)          # newest first
    for r in rows:                               # questions are redacted when stored; redact again so the report never holds PII
        r["question"] = redact(r["question"] or "")[0]
        r["role"] = r["role"] or "visitor"
    lines = ["# Banking Help Desk: audit report", "",
             f"_Generated {datetime.datetime.now():%d %b %Y %H:%M} from this machine's audit trail, the same data as the admin "
             "**Audit log** page._", "",
             "## 1. What the audit trail records", "",
             "Every question asked in any portal (customer website, engineer console or admin) adds one row: when it was asked, "
             "the signed-in user (or a visitor), their role, when that user last signed in, the question and how it ended. "
             "A question handed to a support engineer shows the hand-over's current state: waiting, with which engineer, "
             "resolved by whom, or cancelled when no engineer accepted it in time.", "",
             "- **Database:** `.state/memory.db` (tables `audit` and `logins`), read by the admin **Audit log** page and by this report.",
             "- **Privacy:** questions pass through the same PII redactor as the chat before they are stored, so card numbers, "
             "phone numbers, e-mail addresses and account numbers never appear. Engineers cannot open the audit log; it is admin only.",
             "- **Outcomes:** answered from the guides, answered from bank systems (account or transaction data, incident status), "
             "greeting, asked to clarify, declined (off-topic or unsafe), no answer in the guides, handed to an engineer, "
             "no engineer available, hand-over cancelled.", "",
             "## 2. Summary", ""]
    if not rows:
        lines += ["No questions have been recorded on this machine yet. Start the app (`python app.py`), sign in, ask a few "
                  "questions in the customer, engineer and admin portals, and run this report again.", "",
                  "## 3. Outcomes", "", "None.", "", "## 4. By role", "", "None.", "", "## 5. By user", "", "None.", "",
                  "## 6. Audit log", "", "None."]
    else:
        n = len(rows)
        first, last = rows[-1]["ts"], rows[0]["ts"]
        users = {r["user_id"] for r in rows if r["user_id"]}
        handed = [r for r in rows if r["handoff"]]
        h_out = Counter(next((k for k in ("Resolved", "With engineer", "Waiting", "Hand-over cancelled") if r["resolution"].startswith(k)), "")
                        for r in handed)
        lines += [table(["Measure", "Value"], [
            ["Period covered", f"{when(first)} to {when(last)}"],
            ["Questions recorded", n],
            ["Chat sessions", len({r["session"] for r in rows})],
            ["Signed-in users who asked questions", len(users)],
            ["Questions from visitors (not signed in)", sum(not r["user_id"] for r in rows)],
            ["Questions handed to an engineer", len(handed)],
            ["  of which resolved / with an engineer / waiting / cancelled",
             " / ".join(str(h_out.get(k, 0)) for k in ("Resolved", "With an engineer", "Waiting for an engineer", "Hand-over cancelled"))],
        ]), "", "## 3. Outcomes", ""]
        oc = Counter(outcome(r["resolution"]) for r in rows)
        lines += [table(["Outcome", "Questions", "Share"], [[k, c, f"{c / n * 100:.1f}%"] for k, c in oc.most_common()]
                        + [["**Total**", f"**{n}**", "100%"]]), "", "## 4. By role", ""]
        by_role = defaultdict(list)
        for r in rows:
            by_role[r["role"]].append(r)
        lines += [table(["Role", "Questions", "Users", "Answered", "Handed to an engineer", "Other outcomes"],
                        [[ROLES.get(k, k.capitalize()), len(v), len({r["user_id"] for r in v if r["user_id"]}) or "–",
                          sum(outcome(r["resolution"]).startswith("Answered") for r in v),
                          sum(bool(r["handoff"]) for r in v),
                          sum(not outcome(r["resolution"]).startswith("Answered") and not r["handoff"] for r in v)]
                         for k, v in sorted(by_role.items(), key=lambda kv: -len(kv[1]))]), "", "## 5. By user", ""]
        logins = {x["user_id"]: x for x in mem.logins()}
        by_user = defaultdict(list)
        for r in rows:
            by_user[r["user_id"]].append(r)
        lines += [table(["User", "Role", "Last sign-in", "Questions", "Last question", "Hand-overs"],
                        [[f"{v[0]['user_name']} ({uid})" if uid else "Visitors", ROLES.get(v[0]["role"], v[0]["role"]),
                          when((logins.get(uid) or {}).get("ts")) if uid else "–", len(v), when(v[0]["ts"]), sum(bool(r["handoff"]) for r in v)]
                         for uid, v in sorted(by_user.items(), key=lambda kv: -len(kv[1]))]), "",
                  f"## 6. Audit log ({'last ' + str(limit) + ' of ' + str(n) if n > limit else 'all ' + str(n)} questions, newest first)", "",
                  table(["When", "User", "Role", "Signed in", "Question", "Resolution"],
                        [[when(r["ts"]), r["user_name"], ROLES.get(r["role"], r["role"]).split(" (")[0], when(r["login_ts"]),
                          r["question"] if len(r["question"]) <= 90 else r["question"][:88].rstrip() + "…", r["resolution"]]
                         for r in rows[:limit]])]
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "audit_report.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ["audit_report.md", *to_word_and_pdf(md)]


if __name__ == "__main__":
    print("written:", ", ".join(build()))
