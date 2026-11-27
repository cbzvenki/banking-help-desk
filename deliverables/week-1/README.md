# Week 1: task decomposition and prompt-engineering baseline

**Brief sections I and II.** Gate: *eval set frozen and baseline numbers recorded.*

| File | What it is |
|---|---|
| `01_task_specification.md` | Users, scope, in/out of scope, refusal policy, definition of a correct answer, success metrics |
| `eval_set.jsonl` | 88 gold queries in 9 categories (single guide, follow-up, multi-part, calculator, 4 refusal types, human-in-the-loop). Each row has the expected behaviour, gold guide IDs and required facts |
| `02_prompt_baseline.md` | The four strategies and how Qwen3-8B breaks with prompting alone |
| `baseline_results.json` | Per-strategy accuracy, answer F1, JSON validity, model calls, tokens, and the counted failure modes |

Reproduce: `python -m eval.run_baseline` (code in `eval/run_baseline.py`, prompts in `helpdesk/prompts.py`).

## Gate checklist
- [x] Scope and refusal policy written
- [x] 60–100 gold queries (88), with gold guides and required facts
- [x] Eval set frozen: later weeks never edit `eval/eval_set.jsonl`
- [x] At least 3 prompting strategies (4) run on the same set
- [x] Failure modes of the small model counted, not just described
- [ ] Baseline re-run on the course endpoint (shipped numbers are from the offline simulator)
