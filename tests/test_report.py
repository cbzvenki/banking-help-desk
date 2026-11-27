"""The 12-page technical report template: submission format and content rules."""
import re

from eval import package_deliverables as pd

TEMPLATE = (pd.DOCS / "technical_report_template.md").read_text(encoding="utf-8")


def test_report_has_no_week_numbers_or_banned_wording():
    lower = TEMPLATE.lower()
    assert not re.search(r"\bweeks?\b", lower)
    assert "copilot" not in lower and "85%" not in lower and "kanpur" not in lower and "[name]" not in lower
    assert "frozen and fingerprint-checked" in TEMPLATE


def test_title_page_team_table_and_group():
    assert "Indian Institute of Technology Kharagpur" in TEMPLATE
    assert "Group: IIT KGP GAI and AAI - Capstone Project - Submission - v2" in TEMPLATE
    for name in ("Venkatesh Krishnasamy", "Athreya Gopalakrishna", "Arka Sinha", "Punya Slokabidyabikash Muduli",
                 "Siva Naga Satya Sai Gajula", "Vineet kumar"):
        assert name in TEMPLATE
    assert not re.search(r"[\w.]+@[\w-]+\.\w+", TEMPLATE) and not re.search(r"\b\d{10}\b", TEMPLATE)   # names only: no e-mail addresses or phone numbers
    assert "{{TOC}}" in TEMPLATE and TEMPLATE.count("{{PAGE_BREAK}}") == 2


def test_numbered_headings_feed_the_contents():
    heads = pd.headings(TEMPLATE)
    tops = [t for level, t, _ in heads if level == 1]
    assert tops[0] == "1. Abstract" and len(tops) == 14
    assert [int(t.split(".")[0]) for t in tops] == list(range(1, 15))
    assert all(anchor for level, _, anchor in heads if level == 1)
    xml = pd.contents(heads, [3] * len(heads))
    assert xml.count("<w:p>") == len(heads) and 'w:anchor="sec-abstract"' in xml


def test_knowledge_base_counts_initial_and_now():
    kb = pd.knowledge_base()
    assert kb["kb_initial"] == 500
    assert kb["kb_now"] == kb["kb_customer"] + kb["kb_internal"] == 553
    assert kb["kb_topics"] == 24


def test_other_reports_get_the_submission_format():
    from eval import submission

    assert set(submission.REPORTS) >= {"evaluation_report", "evaluation_summary", "error_report", "audit_report"}
    text = submission.number_headings("## Headline\n### Detail\n### More\n## 2. Kept\n## Next")
    assert text.split("\n") == ["## 1. Headline", "### 1.1 Detail", "### 1.2 More", "## 2. Kept", "## 3. Next"]
    page = submission.cover("EVALUATION REPORT", "x")
    assert "Kharagpur" in page and submission.GROUP in page and all(n in page for n in submission.TEAM)
    assert not re.search(r"[\w.]+@[\w-]+\.\w+", page) and not re.search(r"\b\d{10}\b", page)


def test_evaluation_report_explains_the_approach():
    text = (pd.DOCS / "05_evaluation_report.md").read_text(encoding="utf-8")
    for heading in ("## 1. Evaluation approach", "### 1.4 Scoring rules", "### 1.5 Metrics", "## 10. Limitations and threats to validity"):
        assert heading in text
    assert not re.search(r"\bweek", text.lower()) and "target" not in text.lower()
