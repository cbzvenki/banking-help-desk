"""Load the PDF guide library and split it into chunks.

Text normalisation (words, one_edit_away, guide_sections) is carried over from the
original v1 app so that the BM25 baseline stays comparable.
"""
from dataclasses import dataclass, field
import json
import re
from pathlib import Path
from threading import Lock

from pypdf import PdfReader

STOP = set("a an the i me my mine we our you your this that it its to for of in on at by with and or is are am was were be been do does did can could would should what when where why who which how help please need want about tell show may as get see have has had after before about else then also".split())
ALIASES = {"balances": "balance", "bal": "balance", "signin": "login", "logon": "login", "signing": "login",
           "transactions": "transaction", "transferred": "transfer", "transfers": "transfer", "payments": "payment",
           "charged": "charge", "charges": "charge", "locked": "lock", "blocked": "block", "forgotten": "forgot",
           "lost": "missing", "cheque": "check", "cheques": "check", "statements": "statement",
           "autopay": "automatic", "recurring": "automatic", "cancelled": "cancel", "canceled": "cancel",
           "declined": "decline", "failed": "fail", "unsuccessful": "fail", "shown": "show",
           "withdrawal": "withdraw", "withdrawals": "withdraw", "unauthorised": "unauthorized",
           "otp": "code", "passcode": "code", "mobile": "phone", "application": "app", "dont": "not",
           "cards": "card", "fees": "fee", "loans": "loan", "deposits": "deposit", "refunds": "refund",
           "disputes": "dispute", "alerts": "alert", "notifications": "notification", "emi": "installment",
           "installments": "installment", "instalment": "installment", "wire": "wire", "wires": "wire",
           "abroad": "international", "overseas": "international", "foreign": "international"}


def words(value):
    value = re.sub(r"\b(?:log|sign)[ -]+(?:in|on)\b|\blogging in\b", "login", value.casefold())
    value = re.sub(r"\bone[- ]time (?:password|passcode|code)\b", "code", value)
    value = re.sub(r"\b(?:do not|don['’]t|did not|didn['’]t) recogni[sz]e\b", "unfamiliar", value)
    value = re.sub(r"\b(?:one[- ]time password|otp|verification code)\b", "verification code", value)
    value = re.sub(r"\b(?:did not|didn['’]t|never|doesn['’]t|does not|hasn['’]t) (?:arrive|arrives|receive|arrived|received|come|comes|show up|shows up)\b", "missing", value)
    value = re.sub(r"\b(?:did not|didn['’]t|never) (?:make|authori[sz]e|do)\b", "unauthorized", value)
    value = re.sub(r"\bcash machine\b", "atm", value)
    value = re.sub(r"\bbank app\b", "banking app", value)
    return [ALIASES.get(token, token) for token in re.findall(r"[a-z0-9]+", value)
            if token not in STOP and not token.isdigit() and len(token) > 1]


def one_edit_away(a, b):
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        differences = [i for i, (left, right) in enumerate(zip(a, b)) if left != right]
        if len(differences) <= 1:
            return True
        first, second = differences[:2]
        return len(differences) == 2 and second == first + 1 and a[first] == b[second] and a[second] == b[first]
    shorter, longer = sorted((a, b), key=len)
    return any(shorter == longer[:i] + longer[i + 1:] for i in range(len(longer)))


def guide_sections(page, title):
    clean = " ".join(page.split())
    match = re.search(r"WHAT TO DO\s+1\s+(.+?)\s+2\s+(.+?)\s+WHAT TO CHECK NEXT\s+(.+?)(?:\s+(?:Menu names, eligibility, fees, and processing times vary by bank\.|Internal use only\. Not for customers\.)|$)", clean)
    if match:
        return list(match.groups())
    return [line.strip() for line in page.splitlines() if line.strip() and line.strip() != title][:6]


@dataclass
class Guide:
    id: str            # stable id, e.g. "g083" (guide number from the PDF filename)
    number: int
    title: str
    topic: str
    sections: list
    path: str = field(repr=False)  # relative to the library folder

    @property
    def text(self):
        return "\n".join(self.sections)

    @property
    def audience(self):
        """'internal' for the operations knowledge base (runbooks, postmortems), else 'customer'."""
        return "internal" if self.path.replace("\\", "/").startswith(INTERNAL_LIBRARY) else "customer"

    def public(self):
        return {"id": self.id, "number": self.number, "title": self.title, "topic": self.topic, "sections": self.sections, "audience": self.audience}


@dataclass
class Chunk:
    id: str
    guide_id: str
    text: str
    kind: str


INTERNAL_LIBRARY = "ops-kb/"   # internal runbooks / postmortems: never retrieved for customers
CUSTOMER_LIBRARY = "guides"
LOGS_FOLDER = "ops-logs"
# Short folder names keep every extracted path well under the Windows 260-character limit;
# TOPIC_FOLDERS maps each folder to the topic name shown to people.
TOPIC_FOLDERS = {
    "01-online-access": "Online banking access", "02-balances-statements": "Balances and statements",
    "03-account-opening": "Account opening and maintenance", "04-debit-cards": "Debit card basics and controls",
    "05-card-disputes": "Card payment disputes and refunds", "06-domestic-transfers": "Domestic transfers",
    "07-intl-transfers": "International transfers", "08-bill-payments": "Bill payments and direct debits",
    "09-atm-cash": "ATM cash and deposits", "10-checks-drafts": "Checks and bank drafts",
    "11-credit-cards": "Credit card accounts and payments", "12-personal-loans": "Personal and vehicle loans",
    "13-mortgages": "Mortgages and home loans", "14-savings-deposits": "Savings and term deposits",
    "15-fraud-security": "Fraud and account security", "16-notifications": "Notifications and digital tools",
    "17-fees-overdrafts": "Fees, overdrafts, and payroll", "18-customer-service": "Customer service and accessibility",
    "19-small-business": "Small business banking", "20-upi": "UPI payments in India",
    "21-txn-failures": "Transaction failures and outages", "22-runbooks": "Incident runbooks",
    "23-postmortems": "Incident postmortems", "24-platform-ops": "Platform operations",
}
FILLER = set("a an the to for of that your you with on in and from is it its by at or".split())


def short_name(number, title, limit=40):
    """File name for a guide PDF: number plus a short slug of the title (e.g. 108-challenge-card-charge-already-canceled.pdf)."""
    parts = [w for w in re.sub(r"[^a-z0-9]+", " ", title.lower()).split() if w not in FILLER]
    out = ""
    for w in parts:
        if len(out) + len(w) + 1 > limit:
            break
        out = f"{out}-{w}" if out else w
    return f"{number:03d}-{out or 'guide'}.pdf"


def topic_of(folder_name):
    if folder_name in TOPIC_FOLDERS:
        return TOPIC_FOLDERS[folder_name]
    return folder_name[3:] if re.match(r"^\d\d[ -]", folder_name) else folder_name
SECTION_NAMES = ["Step 1", "Step 2", "What to check next"]


def chunk_guides(guides, strategy):
    """Chunking strategies compared in eval/run_retrieval.py.

    doc            one chunk per guide (title + all sections)
    section        one chunk per section, each prefixed with the guide title  (default)
    section_bare   one chunk per section without the title (ablation: is title context needed?)
    window         fixed 24-word windows with 12-word overlap over the raw text, no structure
    """
    chunks = []
    for g in guides:
        if strategy == "doc":
            chunks.append(Chunk(f"{g.id}#0", g.id, f"{g.title}. {' '.join(g.sections)}", "doc"))
        elif strategy in ("section", "section_bare"):
            for i, sec in enumerate(g.sections):
                prefix = f"{g.title}. " if strategy == "section" else ""
                chunks.append(Chunk(f"{g.id}#{i}", g.id, prefix + sec, SECTION_NAMES[i] if i < 3 else "Section"))
        elif strategy == "window":
            tokens = f"{g.title}. {' '.join(g.sections)}".split()
            size, stride = 24, 12
            for n, start in enumerate(range(0, max(1, len(tokens) - stride), stride)):
                chunks.append(Chunk(f"{g.id}#{n}", g.id, " ".join(tokens[start:start + size]), "window"))
        else:
            raise ValueError(f"unknown chunking strategy {strategy}")
    return chunks


class Corpus:
    """All guides, loaded once and cached to disk as JSON (PDF parsing is the slow part)."""

    def __init__(self, folder: Path, cache_dir: Path):
        self.folder = Path(folder).resolve()
        self.cache = Path(cache_dir) / "corpus.json"
        self.lock = Lock()
        self.guides = {}
        self.skipped = 0
        self.load()

    def _stamp(self):
        files = []
        for path in sorted(self.folder.rglob("*.pdf")):
            try:
                if path.resolve().is_relative_to(self.folder):
                    st = path.stat()
                    files.append([str(path.relative_to(self.folder)), st.st_size, int(st.st_mtime)])
            except OSError:
                continue
        return files

    def load(self):
        with self.lock:
            stamp = self._stamp()
            if self.cache.exists():
                try:
                    data = json.loads(self.cache.read_text(encoding="utf-8"))
                    if data.get("stamp") == stamp:
                        self.guides = {g["id"]: Guide(**g) for g in data["guides"]}
                        self.skipped = data.get("skipped", 0)
                        return
                except (ValueError, TypeError, KeyError):
                    pass
            guides, skipped = {}, 0
            for rel, _, _ in stamp:
                path = self.folder / rel
                try:
                    reader = PdfReader(path)
                    title = (reader.metadata.title if reader.metadata else None) or path.stem
                    sections = []
                    for page in reader.pages:
                        sections.extend(guide_sections(page.extract_text() or "", title))
                    if not sections:
                        skipped += 1
                        continue
                    m = re.match(r"^(\d+)", path.stem)
                    number = int(m.group(1)) if m else len(guides) + 1
                    topic = topic_of(path.parent.name)
                    gid = f"g{number:03d}"
                    guides[gid] = Guide(gid, number, title, topic, sections, rel)
                except Exception:
                    skipped += 1
            self.guides, self.skipped = guides, skipped
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            self.cache.write_text(json.dumps({"stamp": stamp, "skipped": skipped,
                                              "guides": [g.__dict__ for g in guides.values()]}), encoding="utf-8")

    @property
    def topics(self):
        out = {}
        for g in self.guides.values():
            out.setdefault(g.topic, []).append(g.id)
        return out
