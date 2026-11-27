# 3. RAG over a real corpus (Week 2)

**Corpus.** 500 PDF help guides in 20 topics (`data/guides`), extended to 547 guides in 24 topics: the transaction-failure extension added 13 customer articles plus 23 internal runbooks, postmortems and references in `data/ops-kb` (only retrieved for the support-engineer role), and the customer portal added 11 standard FAQs (account opening and closure, KYC, IFSC, branch timings, deposits, tax certificates). Each guide has a title, two action steps and a "what to check next" section. Text is extracted with pypdf and cached in `.state/corpus.json`.

## Chunking experiments (`helpdesk/corpus.py`, `chunk_guides`)

| Strategy | Chunks | Idea |
|---|---|---|
| `doc` | 547 | whole guide as one chunk |
| `section` (default) | 1,608 | one chunk per section, prefixed with the guide title |
| `section_bare` | 1,608 | ablation: sections without the title |
| `window` | ~1,590 | 24-word sliding window, 12-word overlap, no structure |

Chunk scores are aggregated to guide level (max), because answers cite guides.

## Hybrid retrieval (`helpdesk/retrieval.py`)

1. **BM25 (sparse)**: the v1 normaliser (synonyms such as cheque→check and OTP→verification code, sign-in variants, "didn't arrive"→missing) plus single-edit typo correction against the corpus vocabulary.
2. **Dense**: the course embeddings endpoint (`bge-small-en-v1.5`, 384-d, with the bge query instruction prefix, batches of 16, retry on capacity errors, on-disk cache). If the endpoint is unreachable, a local LSA model (TF-IDF → 256-d SVD) is used so the app still runs.
3. **Fusion**: Reciprocal Rank Fusion, `score = Σ 1/(60 + rank)`, over the top 50 of each list.
4. **Reranker**: a query-guide cross-feature scorer over the fused top 20:
   `0.34·title coverage + 0.20·body coverage + 0.14·bigram match + 0.20·dense cosine + 0.12·fusion score`.
   The top score doubles as the **answerability signal**: below 0.30, the agent says no guide covers the question.
   In the report, discuss why a feature reranker was chosen over a cross-encoder: no GPU, no model download, and every score can be explained (see the Retrieval lab). Also note the option to swap in an LLM listwise reranker on the endpoint.

## Citation grounding

The writer only sees guides the executor read, numbered `[1]…[n]`. The critic rejects citations outside that range and drafts with under 60% grounded content words. Sources in the UI open the original PDF.

## Retrieval measured separately (`python -m eval.run_retrieval`)

recall@1/3/5/10, MRR and nDCG@5 over the 67 eval items with gold guides, for every chunking × mode pair (16 configs), measured with the real bge-small-en-v1.5 embeddings on the 547-guide corpus (`eval/results/retrieval.json`):

| Finding | Evidence (section chunks unless noted) |
|---|---|
| Title context is essential | `section_bare` BM25 R@5 0.321 vs `section` 0.843 |
| Dense retrieval is strongest | R@5: BM25 0.843, dense 0.963, hybrid 0.948, hybrid + rerank 0.925 |
| Best overall | whole-guide dense: R@1 0.776, R@5 0.970, MRR 0.904 |
| The feature reranker does not help with bge | MRR 0.868 (hybrid) → 0.838 (hybrid + rerank) |
| Reranker rescues untitled chunks | `section_bare` R@5 0.403 (hybrid) → 0.746 (hybrid + rerank) |

With the offline LSA vectors the order was the reverse (fusion and reranking won), so these real numbers changed the conclusion. The agent still uses hybrid + rerank, because BM25 protects exact terms and the reranker score is the answerability signal; switching the agent to dense retrieval is the first thing to test next.

**Why measure separately?** With a weak generator, a wrong answer can come from a retrieval miss or from a reasoning error. The failure taxonomy uses the agent's own search results to tell them apart (see `05_evaluation_report.md`).
