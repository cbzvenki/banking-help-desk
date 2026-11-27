# Final deliverables

| Deliverable | File |
|---|---|
| Repository | the whole project folder |
| Trace dashboard | app's Traces page; `screenshots/traces.png`; `../week-4/traces_summary.md` |
| Evaluation report | `evaluation_report.md` |
| 12-page technical report | `technical_report.docx` (edit this), `technical_report.pdf`, `technical_report.md` |
| Evaluation summary | `evaluation_summary.docx`, `evaluation_summary.pdf`, `evaluation_summary.md` (`python -m eval.summary_report`) |
| Error log and error classification report (categories, components, trends, top errors, causes and fixes, hand-over times, traces) | `error_report.docx`, `error_report.pdf`, `error_report.md` (`python -m eval.error_report`, run where the app ran) |
| Audit report: who signed in, what they asked, how it ended | `audit_report.docx`, `audit_report.pdf`, `audit_report.md` (`python -m eval.audit_report`, run where the app ran) |
| 10-minute demo | `demo_script.md`, screenshots in `screenshots/` |
| Manual test guide: how to open each portal, sign in and check each behaviour, with expected results | `test_guide.docx`, `test_guide.pdf` |
| Scope extension (transaction failures) | `../extension-incident-rca/`; screenshots `screenshots/incident-*.png`, `chat-transaction.png`, `chat-engineer.png` |

The technical report is generated from `docs/technical_report_template.md` with the latest numbers. Regenerate it, the evaluation summary and the error report with `python -m eval.package_deliverables` after an evaluation run.
