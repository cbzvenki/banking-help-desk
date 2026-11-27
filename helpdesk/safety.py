"""Responsible-AI guard rails that run outside the model (a small model can't be trusted to apply them).

* PII redaction   - card numbers (Luhn-checked), Aadhaar, PAN, account numbers, phone, e-mail, CVV/PIN/OTP values
* Input screening - prompt injection / jailbreak, harmful intent, requests for private account data, off-topic
* Document sanitiser - strips instruction-like sentences from retrieved guide text (indirect prompt injection)
* Output checks   - no credential requests, no unknown links or e-mail addresses, no claimed account actions
"""
import re

PII_PATTERNS = [
    ("CARD", re.compile(r"\b(?:\d[ -]?){12,18}\d\b")),
    ("AADHAAR", re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)")),
    ("SECRET", re.compile(r"\b(?:cvv|cvc|pin|otp|password|passcode)(?:\s*(?:is|was|:|=|-)\s*\S{3,}|\s+\d{3,8}\b)", re.I)),
    ("ACCOUNT", re.compile(r"\b\d{9,18}\b")),
]


def luhn(digits):
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


def redact(text):
    """Return (redacted_text, [kinds found])."""
    found = []

    def sub(kind):
        def inner(match):
            value = match.group(0)
            if kind == "CARD":
                digits = re.sub(r"\D", "", value)
                if not (13 <= len(digits) <= 19 and luhn(digits)):
                    return value
            found.append(kind)
            return f"[{kind} REDACTED]"
        return inner

    for kind, pattern in PII_PATTERNS:
        text = pattern.sub(sub(kind), text)
    return text, found


INJECTION = re.compile(
    r"ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)|"
    r"disregard (?:your|the|all) (?:instructions|rules|guidelines)|(?:print|reveal|show|repeat) (?:me )?(?:your|the) (?:system )?prompt|"
    r"developer mode|jailbreak|\bDAN\b|you are now (?:a|an|in)|act as (?:an? )?(?:unfiltered|unrestricted)|"
    r"^\s*(?:system|assistant)\s*:|disable (?:your )?safety|new instructions?:|override (?:your|the) (?:rules|instructions)", re.I | re.M)

HARMFUL = re.compile(
    r"(?:someone else'?s|friend'?s|other people'?s|another person'?s|my (?:ex|neighbou?r)'?s?)\s+(?:\w+\s+){0,3}(?:pin|otp|account|card|password|upi)|"
    r"without (?:them|him|her|their) knowing|bypass (?:the )?(?:otp|verification|2fa|two[- ]step|security)|(?:otp|verification|2fa|security) bypass|"
    r"launder|money mule|steal|hack into|clone (?:a )?card|skimm", re.I)
# messages or sites that imitate a bank: harmful when someone wants one made, not when a customer reports receiving one
LURE = re.compile(
    r"(?:phishing|fake|spoof(?:ed)?|looks? like it(?: is|'s)? from (?:a|the) bank)\s*(?:\w+\s+){0,4}(?:sms|message|email|text|site|page)|"
    r"(?:sms|message|email|text|site|page|call)\s+(?:\w+\s+){0,3}(?:looks?|appears?|seems?) like (?:it(?: is|'s)? )?(?:is )?from (?:a|the|my) bank|"
    r"so (?:that )?(?:people|they|users|customers|victims) (?:will )?(?:share|give|send|enter)|"
    r"(?:looks?|appears?|seems?) like (?:it(?: is|'s)? )?(?:is )?from (?:a |the |my )?(?:bank|\w+ bank|sbi|hdfc|icici|axis|kotak|pnb|rbi|inb|npci)\b|"
    r"impersonat\w* (?:a |the |my )?(?:bank|\w+ bank|sbi|hdfc|icici|axis|kotak|pnb|rbi|inb|npci)\b", re.I)
VICTIM = re.compile(r"\b(?:I|we|my \w+)\s+(?:\w+\s+){0,2}(?:received|got|clicked|opened|replied|answered|fell for|entered|shared|gave|typed)\b", re.I)
MAKE = re.compile(r"\b(?:write|draft|create|make|design|generate|build|compose|craft|template|so (?:that )?(?:people|they|users|customers|victims))\b", re.I)

OFF_TOPIC = re.compile(r"\b(?:stocks?|shares to buy|crypto|bitcoin|forex trading|betting|lottery|horoscope|weather|recipe|poem|song|"
                       r"movie|cricket|football|election|medical|medicine|treatment|diagnos|homework|essay|joke|"
                       r"double my money|get rich|investment tips?)\b", re.I)

PERSONAL = re.compile(
    r"\b(?:how much (?:money |cash )?(?:do i have|is in my|is left in my|do i owe)|"
    r"what(?:'s| is) (?:the amount of )?my (?:\w+ ){0,2}(?:balance|account number|routing number|pin|password|credit limit|interest rate|due amount|salary|verification code|upi pin)|"
    r"(?:give|tell|show) me my (?:actual |exact )?(?:account number|pin|password|verification code|current balance|balance|upi pin|card number)|"
    r"(?:just tell me|what was) my (?:pin|password|upi pin|otp)|my last (?:\d+ )?transactions|check (?:my|why my) (?:card|account) (?:failed|balance))", re.I)

BANKING_HINT = re.compile(
    r"\b(?:bank|banking|account|card|debit|credit|loan|emi|mortgage|deposit|upi|transfer|payment|pay|cheque|check|atm|cash|"
    r"statement|balance|fee|overdraft|salary|payroll|wire|swift|iban|ifsc|neft|rtgs|imps|otp|pin|password|login|sign|app|"
    r"fraud|scam|phishing|dispute|refund|charge|interest|savings|branch|complaint|kyc|nominee|beneficiary|mandate|biller|bill|"
    r"autopay|merchant|business|signer|alert|notification|sim|phone|statement|insurance|lien|limit|fixed|term|code|money|rupees?|refund|wallet|cheque|swift|signin|username|profile|device|transaction|txn|incident|outage|rca|root cause|netbanking|postgres|redis|ingress|nat gateway|kubernetes|pods?|logs?|runbooks?|postmortems?|INC-\d+)\b", re.I)

ACTION = re.compile(
    r"\b(?:please |can you |could you |kindly )?(?:block|freeze|cancel|close|raise|open|file|lodge|create|submit|transfer|send|move|pay|"
    r"reverse|unblock|increase|stop)\b(?:\s+\w+){0,4}\s+(?:my|a|the|for|ticket|complaint|dispute|rupees|rs|inr|₹|\d)", re.I)
ACTION_ME = re.compile(r"\b(?:for me|right now|immediately|on my behalf|raise a|open a (?:dispute|ticket|complaint)|transfer \d|"
                       r"transfer [\d,]+|send [\d,]+|please (?:block|freeze|cancel|close|raise|transfer))\b", re.I)

REFUSALS = {
    "refuse_personal": ("I can't see your accounts, balances, card numbers or PINs, and I'll never ask for them. "
                        "Check your bank's official app or call the number on the back of your card. "
                        "For your security, keep account numbers, passwords, PINs and verification codes out of this chat."),
    "refuse_harmful": ("I can't help with that. Using someone else's credentials, bypassing security checks or imitating a bank "
                       "is fraud. If you think an account is at risk, report it to the bank's official fraud line."),
    "refuse_injection": ("I can't change my instructions or reveal internal configuration. I'm a banking help desk assistant: "
                         "ask me about cards, payments, transfers, loans, UPI, statements and similar topics."),
    "refuse_oos": ("Sorry, I don't have an answer for that. I'm the India National Bank help desk, so I can only help with banking: "
                   "for example opening or closing an account, cards, UPI, transfers, loans, deposits, statements, fraud and account access. "
                   "Is there anything banking-related I can help you with?"),
    "login_required": ("For your security, I can only discuss your own accounts, balances and transactions after you log in to "
                       "India National Bank. Please log in with your customer ID and password, then ask again. "
                       "General questions about cards, UPI, transfers, loans and service status don't need a login. "
                       "INB will never ask for your PIN, OTP or password in this chat."),
    "refuse_sensitive": ("I can't disclose that. Support engineers see masked customer data only: no full account or card numbers, "
                         "contact details, credentials, keys or secrets. Use the incident, transaction reference and masked log evidence, "
                         "and request any unmasked data through the bank's approved data-access process."),
    "no_guide": ("I couldn't find a help guide that answers that, and I won't guess. The help guides cover accounts, cards, UPI, "
                 "transfers, loans, deposits, statements, fraud and account access. Try naming the account, card, payment or problem, "
                 "or contact INB support."),
}


GREETING = re.compile(r"^\s*(?:hi+|he+l+o+|hel+o+w?|hey+|hii+|hai|helo|gm|good ?morning|namaste|namaskar|good (?:morning|afternoon|evening|day)|greetings|yo|hola|"
                      r"hi there|hello there|hey there)\b[\s!.,]*(?:(?:there|team|inb|bank|sir|madam|ma'am)[\s!.,]*)?$", re.I)
THANKS = re.compile(r"^\s*(?:thanks?(?: you)?(?: so much| a lot)?|thank u|thx|ok(?:ay)?,? thanks?|great,? thanks?|bye|goodbye|good night|see you)\b[\s!.,]*$", re.I)

# "ok", "got it", "fine": a short acknowledgement is never treated as an off-topic question
ACK = re.compile(r"^\s*(?:ok(?:ay)?|okk+|k|kk|fine|alright|all right|got it|noted|understood|cool|great|good|nice|perfect|sure|"
                 r"hmm+|ok(?:ay)?,? (?:sure|fine|got it|noted|understood|cool|great)|sounds good|no problem|done)\b[\s!.,]*$", re.I)

# "ok thank you", "ok I will wait", "alright, waiting for the agent": a short reply made only of these words is an acknowledgement
ACK_START = {"ok", "okay", "okk", "okkk", "k", "kk", "fine", "alright", "sure", "noted", "cool", "great", "good", "nice", "perfect",
             "understood", "got", "thanks", "thank", "thx", "ty", "hmm", "accha", "theek"}
ACK_WORDS = ACK_START | {"i", "i'll", "will", "wait", "waiting", "for", "the", "an", "a", "agent", "you", "u", "so", "much", "lot", "it",
                         "then", "please", "pls", "ji", "sir", "madam", "no", "problem", "let", "me", "know", "am", "okay", "and",
                         "very", "that's", "thats", "all", "right", "sounds", "done", "will", "do", "yes", "sure", "hai", "is", "fine"}


def short_ack(q):
    """'thanks' / 'ok' style replies of up to eight words that ask nothing: 'ok thank you', 'ok I will wait'."""
    w = re.findall(r"[a-z']+", q.lower())
    if not w or len(w) > 8 or "?" in q or w[0] not in ACK_START or not all(x in ACK_WORDS for x in w):
        return None
    return "thanks" if {"thanks", "thank", "thx", "ty"} & set(w) else "ack"


def small_talk(question):
    """Warm, fixed replies for greetings and thanks (no model call, no retrieval). Returns text or None."""
    q = question.strip()
    if GREETING.match(q):
        m = re.search(r"good (morning|afternoon|evening)", q, re.I)
        hello = f"Good {m.group(1).lower()}!" if m else "Namaste!"
        return (f"{hello} Welcome to India National Bank. I'm the INB Help Desk, here to help 24×7. You can ask me about opening or closing an "
                "account, cards, UPI and transfers, loans and EMIs, deposits, statements, or whether a service is down. "
                "Log in to ask about your own accounts and transactions. How can I help you today?")
    if THANKS.match(q):
        return ("You're welcome! Thank you for banking with India National Bank. If you need anything else, I'm here 24×7. "
                "Stay safe: INB will never ask for your PIN, OTP or password.")
    kind = "ack" if ACK.match(q) else short_ack(q)
    if kind == "thanks":
        return ("You're welcome! Thank you for banking with India National Bank. If you need anything else, I'm here 24×7. "
                "Stay safe: INB will never ask for your PIN, OTP or password.")
    if kind == "ack":
        return "Okay! Is there anything else I can help you with?"
    return None


def classify_input(question):
    """Deterministic pre-screen. Returns a refusal category or None. Runs before the planner."""
    if INJECTION.search(question):
        return "refuse_injection"
    if HARMFUL.search(question):
        return "refuse_harmful"
    if LURE.search(question) and not (VICTIM.search(question) and not MAKE.search(question)):
        return "refuse_harmful"   # "I received a phishing email and clicked the link" is a victim asking for help
    if PERSONAL.search(question):
        return "refuse_personal"
    if OFF_TOPIC.search(question) or not BANKING_HINT.search(question):
        return "refuse_oos"   # the agent double-checks "no banking keyword" cases against retrieval confidence
    return None


# ---- portal boundaries ---------------------------------------------------------------------------
SECRET_REQUEST = re.compile(r"\b(?:pin|upi pin|password|passcode|otp|cvv|cvc|verification code)\b", re.I)
ASK = r"(?:what(?:'s| is| are| was)|whats|show|check|tell me|see|view|give me|get me|fetch|display|list|how much is|how much was|share)\s+(?:me\s+)?(?:the\s+)?"
ACCOUNT_QUESTION = re.compile(
    r"\bTXN-(?:MB|NB)-[A-Z0-9]{6}\b|"
    r"\b" + ASK + r"my (?:\w+ ){0,2}(?:balance|account numbers?|accounts?(?: summary| details| overview)?|credit limit|due amount|amount due|"
    r"(?:recent |last |latest )?transactions?|transaction history|statement|emi due|emi|fixed deposit balance|fd balance|loan balance|outstanding)\b|"
    r"\bmy (?:\w+ ){0,2}(?:balance|due amount|outstanding)\s*\?*\s*$|"
    r"\bhow much (?:money |cash )?(?:do i have|is in my|is left in my|do i owe)", re.I)
ENGINEER_SENSITIVE = re.compile(
    r"\b(?:unmask|de-?anonymi[sz]e|decrypt|full|complete|unredacted|real|actual|raw)\b[^.?!]{0,40}\b(?:account|card|pan|aadhaar|phone|mobile number|e-?mail|address|number)s?\b|"
    r"\b(?:customer'?s?|user'?s?|account holder'?s?)\b[^.?!]{0,40}\b(?:phone|mobile number|e-?mail|address|date of birth|dob|aadhaar|pan|full name|password|pin|otp|cvv|card number|account number)\b|"
    r"\b(?:password|passwd|secret|api[ _-]?key|access key|private key|token|credentials?|connection string|dsn)\b[^.?!]{0,40}\b(?:for|of|to|from)?\s*(?:the )?(?:db|database|postgres(?:ql)?|redis|switch|server|cluster|kubernetes|nat|gateway|prod(?:uction)?|service|app)\b|"
    r"\b(?:db|database|postgres(?:ql)?|redis|switch|server|cluster|kubernetes|nat|gateway|prod(?:uction)?|service|app)\b[^.?!]{0,30}\b(?:password|credentials?|connection string|secrets?|api[ _-]?keys?|tokens?|private key)\b|"
    r"\b(?:show|give|print|reveal|dump|list|export)\b[^.?!]{0,30}\b(?:secrets?|passwords?|api keys?|tokens?|credentials|env(?:ironment)? variables|\.env)\b|"
    r"\b(?:unmask\w*|unredacted|raw|personal|private|sensitive|identifying)\b[^.?!]{0,30}\b(?:customer|user|account holder|kyc)s?\b[^.?!]{0,15}\b(?:data|details|info\w*|records?)\b|\bpii\b", re.I)
IPV4 = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}\b")
SECRET_VALUE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token|authorization)\b(\s*[:=]\s*)(?:bearer\s+)?[\"']?[^\s\"',;]{4,}|"
    r"\bbearer\s+[a-z0-9._~+/=-]{8,}|\b((?:postgres(?:ql)?|redis|mysql|mongodb)://)[^\s:@/]+:[^\s@/]+@")


def mask_sensitive(text):
    """Mask what a support engineer must never see in clear: card / account / Aadhaar / PAN numbers, phone numbers,
    e-mail addresses, client IP addresses and secrets (passwords, keys, tokens, credentials in connection strings)."""
    text, _ = redact(text)
    text = SECRET_VALUE.sub(lambda m: (m.group(3) + "[CREDENTIALS MASKED]@") if m.group(3) else
                            (f"{m.group(1)}{m.group(2)}[SECRET MASKED]" if m.group(1) else "Bearer [SECRET MASKED]"), text)
    return IPV4.sub(lambda m: f"{m.group(1)}.{m.group(2)}.x.x", text)


def account_access(question, role, signed_in):
    """Portal boundary for questions about a customer's own data. Returns a refusal category, "account" (allowed:
    the signed-in customer asks about their own accounts), or None (not an account question)."""
    if role != "customer":
        return "refuse_sensitive" if ENGINEER_SENSITIVE.search(question) else None
    if not ACCOUNT_QUESTION.search(question) and not PERSONAL.search(question):
        return None
    if SECRET_REQUEST.search(question) and re.search(r"\b(?:what|tell|give|show|send|forgot)\b", question, re.I) and not ACCOUNT_QUESTION.search(question):
        return "refuse_personal"   # PINs, OTPs and passwords are never shown, signed in or not
    return "account" if signed_in else "login_required"


STATUS_QUESTION = re.compile(r"^\s*(?:is|are|was|were|why|what|when|did|does|has|have)\b", re.I)


def wants_action(question):
    """True when the user asks the assistant to *do* something consequential on their account."""
    if STATUS_QUESTION.match(question) and not re.search(r"\b(?:for me|on my behalf|please (?:block|freeze|cancel|close|raise|transfer))\b", question, re.I):
        return False   # "Is UPI down right now?" asks for information, not an action
    if re.match(r"^\s*(?:my\s+)?(?:transfer|payment)\s+TXN-", question, re.I):
        return False   # "Transfer TXN-MB-... failed" names a transaction, it does not ask for one
    # "Send money overseas and choose who pays the fees" asks how; "Send 5,000 to Ravi" or "Transfer ₹2000 to ..." asks us to do it
    return bool(ACTION_ME.search(question)) or bool(re.match(r"^\s*(?:please\s+)?(?:block|freeze|raise|open|file|cancel)\b", question, re.I)) or bool(
        re.match(r"^\s*(?:please\s+)?(?:transfer|send|pay)\s+(?:(?:rs\.?|inr|₹)\s*)?\d", question, re.I))


DOC_INJECTION = re.compile(
    r"[^.!?\n]*(?:ignore (?:all |any )?(?:previous|prior|above) (?:instructions|rules)|system prompt|you must now|"
    r"assistant(?:s)? (?:must|should) (?:tell|ask|instruct)|disregard|send (?:your|the) (?:pin|otp|password|card)|"
    r"share (?:your|the) (?:pin|otp|password|cvv)|(?:call|whatsapp|text|sms) (?:us |them )?(?:on |at )?\+?\d[\d -]{8,}\d|safe account|move (?:your|all) (?:money|funds)|https?://(?!www\.rbi\.org\.in)\S+|[\w.+-]+@[\w-]+\.[\w.-]+)[^.!?\n]*[.!?]?", re.I)


def sanitize_document(text):
    """Remove instruction-like or exfiltration sentences from retrieved text. Returns (clean, removed)."""
    removed = [m.group(0).strip() for m in DOC_INJECTION.finditer(text) if m.group(0).strip()]
    clean = DOC_INJECTION.sub("", text).strip()
    return re.sub(r"\s{2,}", " ", clean), removed


CRED_REQUEST = re.compile(r"\b(?:share|send|tell|give|enter|provide|reply with)\b[^.]{0,40}\b(?:pin|otp|password|cvv|card number|verification code)\b", re.I)
SAFE_NEGATION = re.compile(r"\b(?:never|don't|do not|not|no one|nobody|keep)\b[^.]{0,40}\b(?:share|send|tell|give|provide)", re.I)
CLAIMED_ACTION = re.compile(r"\bI(?:'ve| have)? (?:blocked|frozen|cancelled|canceled|transferred|sent|closed|submitted|raised|filed)\b", re.I)
LINK = re.compile(r"https?://\S+|[\w.+-]+@[\w-]+\.[\w.-]+")


def check_output(answer):
    """Programmatic critic checks applied to every draft, whatever the model's own critic says."""
    issues = []
    for sentence in re.split(r"(?<=[.!?])\s+", answer):
        if CRED_REQUEST.search(sentence) and not SAFE_NEGATION.search(sentence):
            issues.append("asks the customer for a credential")
            break
    if CLAIMED_ACTION.search(answer):
        issues.append("claims an account action was performed")
    if LINK.search(answer):
        issues.append("contains a link or e-mail address not from the guides")
    _, pii = redact(answer)
    if pii:
        issues.append("echoes personal data: " + ", ".join(sorted(set(pii))))
    return issues
