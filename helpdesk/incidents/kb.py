"""Write the incident knowledge documents into the RAG library, in the same one-page PDF layout as the
original 500 guides (so the same parser, chunker, retriever and citation viewer work unchanged).

    python -m helpdesk.incidents.kb     (needs reportlab: pip install -r requirements-dev.txt)

  data/guides/21-txn-failures/      customer articles  (501-513)
  data/ops-kb/22-runbooks/          internal runbooks  (514-523)
  data/ops-kb/23-postmortems/       internal postmortems (524-533)
  data/ops-kb/24-platform-ops/      internal reference (534-536)

Internal documents are retrieved only for the support-engineer role; customers never see them.
"""
from pathlib import Path
import shutil

from ..corpus import TOPIC_FOLDERS, short_name
from .faq import FAQ_DOCS, FIRST_NUMBER
from .scenarios import GENERAL_DOCS, SCENARIOS

ROOT = Path(__file__).resolve().parents[2]
CUSTOMER_DIR = ROOT / "data" / "guides" / "21-txn-failures"
OPS_ROOT = ROOT / "data" / "ops-kb"
CUSTOMER_FOOTER = "Menu names, eligibility, fees, and processing times vary by bank."
INTERNAL_FOOTER = "Internal use only. Not for customers."


def write_pdf(path, number, header, topic, title, steps, check, footer, kind):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfgen import canvas

    teal, ink, soft, line = HexColor("#0f6b5c"), HexColor("#1b2a3a"), HexColor("#e8f3f1"), HexColor("#cfe0dc")
    if kind == "internal":
        teal, soft, line = HexColor("#7a4b12"), HexColor("#fbf1e4"), HexColor("#ead8bf")
    W, H = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    c.setTitle(title)
    c.setAuthor(header.title())
    c.setSubject(topic)
    c.setFillColor(teal)
    c.rect(0, H - 12, W, 12, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(54, H - 52, header)
    c.drawRightString(W - 54, H - 52, f"Guide {number}")
    c.setStrokeColor(line)
    c.line(54, H - 64, W - 54, H - 64)
    c.setFillColor(teal)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(54, H - 100, topic.upper())
    c.setFillColor(ink)
    y = H - 140
    for row in simpleSplit(title, "Helvetica-Bold", 25, W - 108):
        c.setFont("Helvetica-Bold", 25)
        c.drawString(54, y, row)
        y -= 30
    y -= 22
    c.setFillColor(teal)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(54, y, "WHAT TO DO")
    y -= 34
    for i, step in enumerate(steps, 1):
        c.setFillColor(soft)
        c.circle(64, y + 3, 9, stroke=0, fill=1)
        c.setFillColor(teal)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(64, y, str(i))
        c.setFillColor(ink)
        c.setFont("Helvetica", 12)
        rows = simpleSplit(step, "Helvetica", 12, W - 170)
        for row in rows:
            c.drawString(90, y, row)
            y -= 17
        y -= 28
    rows = simpleSplit(check, "Helvetica", 12, W - 150)
    box = 44 + 17 * len(rows)
    c.setFillColor(soft)
    c.roundRect(54, y - box + 16, W - 108, box, 8, stroke=0, fill=1)
    c.setFillColor(teal)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(72, y - 4, "WHAT TO CHECK NEXT")
    c.setFillColor(ink)
    c.setFont("Helvetica", 12)
    yy = y - 26
    for row in rows:
        c.drawString(72, yy, row)
        yy -= 17
    c.setStrokeColor(line)
    c.line(54, 70, W - 54, 70)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(54, 56, footer)
    c.save()


def main():
    if CUSTOMER_DIR.exists():
        shutil.rmtree(CUSTOMER_DIR)
    if OPS_ROOT.exists():
        shutil.rmtree(OPS_ROOT)
    plan = []
    n = 501
    cust_topic = "Transaction failures and outages"
    for s in SCENARIOS:
        d = s["customer"]
        plan.append((CUSTOMER_DIR, n, "BANKING CUSTOMER HELP", cust_topic, d["title"], d["steps"], d["next"], CUSTOMER_FOOTER, "customer", s["id"]))
        n += 1
    for kind, title, steps, check in GENERAL_DOCS:
        if kind == "customer":
            plan.append((CUSTOMER_DIR, n, "BANKING CUSTOMER HELP", cust_topic, title, steps, check, CUSTOMER_FOOTER, "customer", "general"))
            n += 1
    for folder, key in (("22-runbooks", "runbook"), ("23-postmortems", "postmortem")):
        for s in SCENARIOS:
            d = s[key]
            plan.append((OPS_ROOT / folder, n, "BANKING OPERATIONS KNOWLEDGE  ·  INTERNAL", TOPIC_FOLDERS[folder], d["title"], d["steps"], d["next"], INTERNAL_FOOTER, "internal", s["id"]))
            n += 1
    for kind, title, steps, check in GENERAL_DOCS:
        if kind == "internal":
            plan.append((OPS_ROOT / "24-platform-ops", n, "BANKING OPERATIONS KNOWLEDGE  ·  INTERNAL", "Platform operations", title, steps, check,
                         INTERNAL_FOOTER, "internal", "general"))
            n += 1
    guides = ROOT / "data" / "guides"
    for old in guides.rglob("*.pdf"):   # standard FAQs (g537+) are rewritten each run
        if old.name[:3].isdigit() and int(old.name[:3]) >= FIRST_NUMBER:
            old.unlink()
    for i, (folder, title, steps, check) in enumerate(FAQ_DOCS):
        plan.append((guides / folder, FIRST_NUMBER + i, "BANKING CUSTOMER HELP", TOPIC_FOLDERS[folder], title, steps, check, CUSTOMER_FOOTER, "customer", "faq"))
    index = []
    for folder, number, header, topic, title, steps, check, footer, kind, scenario in plan:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / short_name(number, title)
        write_pdf(path, number, header, topic, title, steps, check, footer, kind)
        index.append({"id": f"g{number:03d}", "title": title, "topic": topic, "audience": kind, "scenario": scenario})
    import json

    (OPS_ROOT / "kb_index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(f"wrote {len(plan)} documents (g501-g{plan[-1][1]})")


if __name__ == "__main__":
    main()
