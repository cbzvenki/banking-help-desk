# Week 2: retrieval-augmented generation

**Brief section III.** 500 banking help PDFs (within the 500–2,000 range).

| File | What it is |
|---|---|
| `03_retrieval.md` | Chunking experiments, hybrid BM25 + dense (bge-small-en-v1.5), RRF fusion, reranker, citation grounding |
| `retrieval_results.json` | Full grid: 4 chunking strategies × 4 modes, recall@1/3/5/10, MRR, nDCG@5, measured separately from answer quality |

Reproduce: `python -m eval.run_retrieval`. Code: `helpdesk/corpus.py` (chunking), `helpdesk/retrieval.py` (retrieval stages). The Retrieval lab page in the app shows each stage's ranking for any query.

## Gate checklist
- [x] Corpus of 500–2,000 documents
- [x] At least two chunking strategies compared (4)
- [x] Hybrid BM25 + dense retrieval with a reranker
- [x] Answers cite guide IDs; citations are checked
- [x] recall@k reported separately from end-to-end accuracy
- [ ] Re-run with the course embeddings endpoint (the local LSA fallback was used here)
