# Week 3: agentic layer (and first end-to-end evaluation)

**Brief section IV, start of V.**

| File | What it is |
|---|---|
| `04_agent_design.md` | Planner → executor → critic loop, the 10 tools (7 original, 3 added by the transaction-failure extension), SQLite memory, error handling, caps (10 steps, 12k tokens) |
| `agent_results.json` | Per-query end-to-end results: accuracy, completion, tool calls, tokens, cost, latency, failure taxonomy |
| `fault_injection_results.json` | Same run with 30% of model outputs corrupted, to show JSON repair, retry and fallback working |

Reproduce: `python -m eval.run_agent`, and `python -m eval.run_agent --fault-rate 0.3 --name agent_faults` (offline). Code: `helpdesk/agent.py`, `helpdesk/tools.py`, `helpdesk/memory.py`, `helpdesk/llm.py`.

## Gate checklist
- [x] Planner, executor and critic as separate roles with JSON schemas
- [x] At least 3 tools (7), with argument validation and timeouts
- [x] Persistent state across turns (SQLite)
- [x] Handles tool errors, malformed JSON, loops and token caps
- [x] Agent beats the best prompt-only baseline on the same eval set
- [ ] Re-run on the course endpoint
