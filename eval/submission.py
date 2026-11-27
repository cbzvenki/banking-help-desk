"""Submission format shared by the reports: title page (institute, project, group, team names), contents page with page
numbers, numbered sections, and the report Word styles (docs/report_reference.docx, see eval/report_style.py).

The technical report has its own template (docs/technical_report_template.md) and uses the helpers below. The other
reports are written as plain Markdown by their generators; eval.export_docs.to_word_and_pdf passes the ones named in
REPORTS through build(), which adds the title and contents pages to the Word and PDF files (the .md stays plain).
"""
from datetime import date
from pathlib import Path
import re
import shutil

DOCS = Path(__file__).resolve().parent.parent / "docs"
REFERENCE = DOCS / "report_reference.docx"
INSTITUTE = "Indian Institute of Technology Kharagpur"
PROGRAMME = "Executive Post Graduate Programme in Generative AI and Agentic AI"
GROUP = "IIT KGP GAI and AAI - Capstone Project - Submission - v2"
TEAM = ["Venkatesh Krishnasamy", "Athreya Gopalakrishna", "Arka Sinha", "Punya Slokabidyabikash Muduli",
        "Siva Naga Satya Sai Gajula", "Vineet kumar"]   # names only: e-mail addresses and phone numbers are not published
PAGE_BREAK = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'

# report file stem -> (kind shown above the title, subtitle)
REPORTS = {
    "evaluation_report": ("EVALUATION REPORT", "Evaluation approach, results and failure analysis"),
    "evaluation_summary": ("EVALUATION SUMMARY", "The headline results on one page"),
    "error_report": ("ERROR REPORT", "Error log, error classification and evaluation failures"),
    "audit_report": ("AUDIT REPORT", "Who signed in, what they asked and how each question ended"),
}


def _div(style, text):
    return f'::: {{custom-style="{style}"}}\n{text}\n:::\n'


def team_table():
    return "\n".join(["| S. No. | Student Name |", "|----|----------------------------------------------|"]
                     + [f"| {i} | {name} |" for i, name in enumerate(TEAM, 1)])


def cover(kind, subtitle, when=None):
    """Title page in Markdown (pandoc custom styles from the report reference document)."""
    when = when or date.today().strftime("%d %B %Y").lstrip("0")
    return "\n".join([_div("CoverInstitute", INSTITUTE), _div("CoverProgramme", PROGRAMME),
                      _div("CoverKicker", f"CAPSTONE PROJECT: {kind}"), _div("CoverTitle", "Banking Help Desk"),
                      _div("CoverSubtitle", subtitle),
                      _div("CoverMeta", "Track B (API-side): Qwen/Qwen3-8B chat endpoint and bge-small-en-v1.5 embeddings endpoint"),
                      _div("CoverMeta", "Demo bank: India National Bank (INB), a fictional retail bank"),
                      _div("CoverHeading", "Team details"), _div("CoverMeta", f"Group: {GROUP}"), team_table(), "",
                      _div("CoverHeading", when)])


def number_headings(text):
    """'## Retrieval' -> '## 3. Retrieval' and '### Detail' -> '### 3.1 Detail'; already numbered headings keep their numbers."""
    out, n, sub = [], 0, 0
    for line in text.split("\n"):
        m = re.match(r"^(##|###) (.*)$", line)
        if m:
            level, title = m.groups()
            num = re.match(r"^(\d+)(?:\.(\d+))?\.? ", title)
            if level == "##":
                if num:
                    n, sub = int(num.group(1)), 0
                else:
                    n, sub = n + 1, 0
                    line = f"## {n}. {title}"
            elif n:
                if num and num.group(2):
                    sub = int(num.group(2))
                elif not num:
                    sub += 1
                    line = f"### {n}.{sub} {title}"
        out.append(line)
    return "\n".join(out)


def headings(text):
    """(level, title, anchor) of numbered headings: '# 1. Abstract {#sec-abstract}' or '## 6.1 Chunking' (level from the number)."""
    out = []
    for m in re.finditer(r"^#{1,3} ((\d+(?:\.\d+)*)\.? .+?)(?: \{#([\w-]+)\})?\s*$", text, flags=re.M):
        level = m.group(2).count(".") + 1
        if level <= 2:
            out.append((level, m.group(1).strip(), m.group(3)))
    return out


def heading_pages(pdf, heads, first_page=3):
    """Page number of each heading in the built PDF (None when it cannot be found)."""
    try:
        from pypdf import PdfReader

        pages = [[" ".join(line.split()) for line in (p.extract_text() or "").splitlines()] for p in PdfReader(str(pdf)).pages]
    except Exception:
        return [None] * len(heads)
    found, page = [], first_page - 1
    for _, title, _ in heads:
        want = " ".join(title.split())
        hit = next((i for i in range(page, len(pages)) if any(line.startswith(want) for line in pages[i])), None)
        found.append(None if hit is None else hit + 1)
        page = hit if hit is not None else page
    return found


def contents(heads, pages):
    """Table of contents as Word paragraphs: dotted leader, page number, link to the heading when it has an anchor."""
    def esc(t):
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    lines = []
    for (level, title, anchor), page in zip(heads, pages):
        ppr = '<w:pPr><w:pStyle w:val="ContentsLine"/>' + ('<w:ind w:left="360"/><w:spacing w:after="20"/>' if level == 2 else "") + "</w:pPr>"
        rpr = "<w:rPr><w:b/></w:rPr>" if level == 1 else '<w:rPr><w:sz w:val="19"/></w:rPr>'
        runs = f'<w:r>{rpr}<w:t xml:space="preserve">{esc(title)}</w:t></w:r><w:r><w:tab/></w:r><w:r>{rpr}<w:t>{page or ""}</w:t></w:r>'
        lines.append(f"<w:p>{ppr}" + (f'<w:hyperlink w:anchor="{anchor}">{runs}</w:hyperlink>' if anchor else runs) + "</w:p>")
    return "```{=openxml}\n" + "\n".join(lines) + "\n```"


def contents_page(toc):
    return "\n\n".join([PAGE_BREAK, _div("ContentsHeading", "Contents"), toc, PAGE_BREAK, ""])


def build(md):
    """Word and PDF of md (next to it, same name) with title page and contents; md itself is left as plain Markdown."""
    from eval.export_docs import to_word_and_pdf

    md = Path(md)
    kind, subtitle = REPORTS[md.stem]
    body = re.sub(r"\A\s*# [^\n]*\n", "", md.read_text(encoding="utf-8"))   # the title moves to the title page
    body = number_headings(body)
    heads = headings(body)
    work = md.parent / ".submission"
    work.mkdir(exist_ok=True)
    src = work / md.name
    pages, made = [None] * len(heads), []
    try:
        for _ in range(2):   # the first PDF tells which page each heading is on; the second prints those numbers
            src.write_text(cover(kind, subtitle) + "\n" + contents_page(contents(heads, pages)) + body, encoding="utf-8")
            made = to_word_and_pdf(src, REFERENCE)
            pdf = src.with_suffix(".pdf")
            if not pdf.exists():
                break
            pages = heading_pages(pdf, heads)
        for suffix in (".docx", ".pdf"):
            if src.with_suffix(suffix).exists():
                shutil.move(str(src.with_suffix(suffix)), str(md.with_suffix(suffix)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return made
