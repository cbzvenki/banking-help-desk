"""India National Bank (a fictional demo bank): demo users, their accounts, and sign-in tokens.

Three portals, three kinds of user, each with its own sign-in:

* customer  /customer  general questions work without signing in; anything about the customer's own
                       accounts or transactions needs a signed-in customer, and only their own data is shown
* engineer  /engineer  support engineers: incident RCA and logs, never unmasked customer data or secrets
* admin     /admin     the evaluation and operations dashboard

Passwords are stored as salted PBKDF2 hashes. Tokens are HMAC-signed (user, role, expiry). The demo
credentials are listed in README.md; change them (or plug in the bank's identity provider) before any real use.
"""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
import zlib

ROLES = ("customer", "engineer", "admin")
TOKEN_HOURS = 8


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()


# Demo users. Only the salted hashes of the demo passwords are kept in code; the passwords themselves are
# documented for the demo in README.md ("Demo sign-in").
_SEED = [
    # id, role, display name, salt, password hash (of the documented demo password)
    ("INB1001", "customer", "Priya Sharma"),
    ("INB1002", "customer", "Rahul Verma"),
    ("INB1003", "customer", "Ananya Iyer"),
    ("eng.arjun", "engineer", "Arjun Mehta"),
    ("eng.kavya", "engineer", "Kavya Nair"),
    ("admin", "admin", "Help Desk Admin"),
]
DEMO_PASSWORDS = {"customer": "Customer@123", "engineer": "Engineer@123", "admin": "Admin@123"}

ACCOUNTS = {   # static demo data shown to a signed-in customer (masked numbers only)
    "INB1001": [{"type": "Savings account", "number": "XXXX XXXX 4821", "balance": 248_350.75, "ifsc": "INBA0001042"},
                {"type": "Credit card", "number": "XXXX XXXX XXXX 7712", "balance": -18_420.00, "limit": 200_000, "due_date": "2026-12-05"}],
    "INB1002": [{"type": "Salary account", "number": "XXXX XXXX 3307", "balance": 96_120.40, "ifsc": "INBA0000318"},
                {"type": "Fixed deposit", "number": "XXXX XXXX 9054", "balance": 500_000.00, "rate": 7.1, "matures": "2027-08-14"}],
    "INB1003": [{"type": "Savings account", "number": "XXXX XXXX 6648", "balance": 51_870.10, "ifsc": "INBA0002210"},
                {"type": "Home loan", "number": "XXXX XXXX 1195", "balance": -2_845_000.00, "emi": 27_450, "next_emi": "2026-12-07"}],
}
CUSTOMERS = [u[0] for u in _SEED if u[1] == "customer"]


class Users:
    def __init__(self, state_dir):
        self.users = {}
        for uid, role, name in _SEED:
            salt = hashlib.sha256(uid.encode()).hexdigest()[:16]
            self.users[uid.lower()] = {"id": uid, "role": role, "name": name, "salt": salt, "hash": _hash(DEMO_PASSWORDS[role], salt)}
        secret_file = Path(state_dir) / "auth_secret"
        secret = os.getenv("AUTH_SECRET")
        if not secret:
            try:
                secret = secret_file.read_text().strip()
            except OSError:
                secret = secrets.token_hex(32)
                secret_file.parent.mkdir(parents=True, exist_ok=True)
                secret_file.write_text(secret)
        self.secret = secret.encode()

    # ---- sign-in -------------------------------------------------------------------------------
    def login(self, username, password, portal):
        user = self.users.get(str(username or "").strip().lower())
        if not user or not hmac.compare_digest(user["hash"], _hash(str(password or ""), user["salt"])):
            return None
        if user["role"] != portal:
            return None   # each portal has its own users: a customer cannot sign in to the engineer console
        return {"token": self._sign(user), "user": self.public(user)}

    def _sign(self, user):
        body = json.dumps({"u": user["id"], "r": user["role"], "x": int(time.time()) + TOKEN_HOURS * 3600}, separators=(",", ":")).encode()
        mac = hmac.new(self.secret, body, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(body).decode().rstrip("=") + "." + base64.urlsafe_b64encode(mac).decode().rstrip("=")

    def verify(self, token):
        try:
            b64, sig = str(token).split(".")
            body = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
            mac = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
            if not hmac.compare_digest(mac, hmac.new(self.secret, body, hashlib.sha256).digest()):
                return None
            data = json.loads(body)
            user = self.users.get(data["u"].lower())
            if not user or data["x"] < time.time() or user["role"] != data["r"]:
                return None
            return self.public(user)
        except (ValueError, KeyError, TypeError):
            return None

    def get(self, uid):
        user = self.users.get(str(uid).lower())
        return self.public(user) if user else None

    @staticmethod
    def public(user):
        return {"id": user["id"], "role": user["role"], "name": user["name"]}


# ---- which customer owns which transaction ------------------------------------------------------
def owner_of(ref, featured=None):
    """Demo ownership of a transaction reference. The three references each incident features are
    shared out one per demo customer; every other reference is assigned by a stable hash."""
    ref = str(ref).upper()
    for refs in (featured or {}).values():
        if ref in refs:
            return CUSTOMERS[refs.index(ref) % len(CUSTOMERS)]
    return CUSTOMERS[zlib.crc32(ref.encode()) % len(CUSTOMERS)]


def featured_refs(ops):
    if ops is None:
        return {}
    return {iid: [r["ref"] for r in ops.analysis(iid)["featured_refs"]] for iid in ops.ids}


def account_summary(user, ops=None):
    """What a signed-in customer may see about themselves: masked accounts and their recent transactions."""
    recent = []
    if ops is not None:
        feats = featured_refs(ops)
        for iid, refs in feats.items():
            for ref in refs:
                if owner_of(ref, feats) == user["id"]:
                    t = ops.transaction(ref)
                    if t:
                        recent.append({"ref": ref, "date": t["day"], "time": t["time"][:5], "channel": t["channel"], "journey": t["journey"],
                                       "amount": t["amount"], "outcome": t["outcome"]})
    recent.sort(key=lambda r: (r["date"], r["time"]), reverse=True)
    return {"customer": user["name"], "customer_id": user["id"], "accounts": ACCOUNTS.get(user["id"], []), "recent_transactions": recent}
