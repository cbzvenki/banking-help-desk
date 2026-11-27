# 2. Prompt-engineering baseline (Week 1)

**Setup.** One prompt and one model call (three for self-consistency), with no tools, no planner and no critic. Context is the original v1 retriever: BM25 over whole guides, top 3. Code: `eval/run_baseline.py`, prompts in `helpdesk/prompts.py` (`baseline_messages`). Results: `eval/results/baseline.json` and the *Evaluation → Prompt baseline* tab.

| Strategy | What it does |
|---|---|
| Zero-shot | Policy plus a JSON format instruction. Reference point. |
| Few-shot + JSON schema (structured output) | Two worked examples, one of them a refusal. Constrained JSON `{answer, citations, refused}`. |
| Chain-of-thought + self-consistency | A `reasoning` field before the answer. 3 samples at T=0.7, majority vote on (refused, citations). |
| Decomposition | Model lists the sub-questions in `parts`, answers each, then combines. |

## How a small model breaks (failure characterisation)

The harness counts these automatically for every strategy:

| Failure mode | How it is detected | What we changed in the agent because of it |
|---|---|---|
| Invalid JSON (prose around it, single quotes, truncation) | `extract_json` fails | Tolerant extraction, repairs, schema-validated retries with the error fed back, and constrained decoding where supported |
| Invalid citation (`[4]` when 3 guides were given) | citation number out of range | Critic checks every citation; extractive fallback |
| Missed refusal | refuse-labelled item answered | Deterministic guard before the planner |
| Over-refusal | answerable item refused | Refusal decided by code plus retrieval confidence, not by the model's mood |
| Wrong guide | no gold guide cited | Hybrid retrieval and reranker; executor reads the top guides |
| Incomplete multi-part | some gold guides cited | Planner sub-questions, one search each; critic coverage check |
| Arithmetic without a tool | numbers wrong | EMI and deposit calculators; critic verifies the stated numbers |
| Claimed action | "I have blocked your card" | Code-enforced human-in-the-loop and an output check |

### Qwen3-8B specifics (watch for these in the real run)
- **Thinking mode** is on by default and can use up the 1024-token output cap inside `<think>`. The client sends `chat_template_kwargs.enable_thinking=false`, falls back to the `/no_think` soft switch, and strips any `<think>` block.
- **One active request per key.** Self-consistency triples the calls. On the real endpoint it used about 3.6 times the tokens and 6 times the latency of zero-shot.
- Expect JSON drift under long contexts. Track `json_valid_rate` per strategy.

## Results

Real Qwen/Qwen3-8B runs, 88 queries. The exact numbers of the latest run are in `eval/results/baseline.json` and the evaluation report; two runs on the endpoint differed by at most two points per strategy.

Few-shot + JSON is the best single prompt (about 68%): the examples teach the model when to refuse, so missed refusals fall from 10 (zero-shot) to 1. Chain-of-thought with self-consistency picks the wrong guide least often and leaves the fewest multi-part answers incomplete, but its votes do not fix refusals, and it costs about 3.6 times the tokens and about 6 times the latency of zero-shot. Decomposition gives the best answer F1 at almost no extra cost. Every strategy still picks the wrong guide 12 to 16 times with keyword retrieval, and none does arithmetic reliably, which is why Week 2 moved to dense and hybrid retrieval and the agent uses calculator tools.
