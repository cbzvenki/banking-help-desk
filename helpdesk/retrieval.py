"""Hybrid retrieval: BM25 + dense vectors, fused with Reciprocal Rank Fusion, then reranked.

Dense vectors come from the course embeddings endpoint when EMBED_MODEL is set; otherwise a
local LSA model (TF-IDF -> truncated SVD, 256 dims) is used so the app works offline.

Two rerankers are available after fusion: the weighted feature reranker ("hybrid_rerank") and an
optional cross-encoder ("hybrid_ce", see crossencoder.py). If the cross-encoder model cannot be
loaded, "hybrid_ce" falls back to the feature reranker and the search result says so.
"""
from functools import lru_cache
import hashlib
import json
import math
import re
import time

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

from .corpus import chunk_guides, one_edit_away, words
from .crossencoder import CrossEncoderReranker
from .errorlog import log_error

RRF_K = 60
MODES = ["bm25", "dense", "hybrid", "hybrid_rerank", "hybrid_ce"]
CE_POOL = 20   # fused candidates the cross-encoder rescores


def stem(token):
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def stems(text):
    return [stem(t) for t in words(text)]


class LocalEmbedder:
    """Offline dense encoder (Latent Semantic Analysis). Captures co-occurrence, e.g. 'stolen' ~ 'freeze'."""

    name = "local-lsa-256"

    def __init__(self, texts, dims=256):
        self.vec = TfidfVectorizer(tokenizer=stems, lowercase=False, token_pattern=None, ngram_range=(1, 2),
                                   sublinear_tf=True, min_df=1)
        matrix = self.vec.fit_transform(texts)
        dims = min(dims, matrix.shape[1] - 1, matrix.shape[0] - 1)
        self.svd = TruncatedSVD(n_components=dims, random_state=7)
        self.svd.fit(matrix)

    def encode(self, texts, query=False):
        out = self.svd.transform(self.vec.transform(texts))
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)


class RemoteEmbedder:
    """OpenAI-compatible /embeddings endpoint, with an on-disk cache so the corpus is embedded once."""

    def __init__(self, settings, cache_dir):
        import httpx

        self.name = "remote:" + settings.embed_model
        self.model = settings.embed_model
        self.url = settings.embed_base_url + "/embeddings"
        key = settings.embed_api_key or settings.llm_api_key
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.client = httpx.Client(timeout=60, verify=settings.verify(settings.embed_ca_cert or settings.llm_ca_cert))
        self.batch = max(1, settings.embed_batch)
        self.cache_file = cache_dir / f"emb-{hashlib.sha1(self.name.encode()).hexdigest()[:8]}.json"
        self.cache = json.loads(self.cache_file.read_text()) if self.cache_file.exists() else {}

    def encode(self, texts, query=False):
        if query and "bge" in self.model.lower():
            texts = ["Represent this sentence for searching relevant passages: " + t for t in texts]
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        missing = [t for t, k in zip(texts, keys) if k not in self.cache]
        for start in range(0, len(missing), self.batch):
            batch = missing[start:start + self.batch]
            for attempt in range(5):   # the shared server returns capacity errors under load: back off and retry
                r = self.client.post(self.url, headers=self.headers, json={"model": self.model, "input": batch})
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 4:
                    time.sleep(1.5 * (2 ** attempt))
                    continue
                r.raise_for_status()
                break
            for t, item in zip(batch, sorted(r.json()["data"], key=lambda d: d["index"])):
                self.cache[hashlib.sha1(t.encode()).hexdigest()] = item["embedding"]
        if missing:
            self.cache_file.write_text(json.dumps(self.cache))
        out = np.array([self.cache[k] for k in keys], dtype=np.float32)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


class Retriever:
    def __init__(self, corpus, settings, chunking=None, embedder=None):
        self.corpus = corpus
        self.settings = settings
        self.chunking = chunking or settings.chunking
        self.guides = list(corpus.guides.values())
        self.chunks = chunk_guides(self.guides, self.chunking)
        tokenised = [words(c.text) for c in self.chunks]
        self.bm25 = BM25Okapi(tokenised)
        self.vocabulary = {t for row in tokenised for t in row}
        if embedder is not None:
            self.embedder = embedder
        else:
            self.embedder = None
            if settings.embed_model and settings.embed_base_url:
                try:
                    self.embedder = RemoteEmbedder(settings, settings.state_dir)
                    self.chunk_vecs = self.embedder.encode([c.text for c in self.chunks])
                except Exception as error:   # endpoint down / no network: keep the app usable
                    print(f"[retrieval] embedding endpoint unavailable ({type(error).__name__}: {error}); using local LSA vectors")
                    log_error("embedding_fallback", f"at start-up: {type(error).__name__}: {error}", source="retrieval")
                    self.embedder = None
            if self.embedder is None:
                self.embedder = LocalEmbedder([f"{g.title}. {g.text}" for g in self.guides])
        self.auto_mode = settings.retrieval_mode == "auto"
        if settings.retrieval_mode == "auto":
            # the deployed mode is the one that measured best in the retrieval grid for this embedder:
            # with bge-small dense alone ranks best (MRR 0.896 vs 0.838 for hybrid+rerank); with local LSA vectors hybrid+rerank does
            settings.retrieval_mode = "dense" if isinstance(self.embedder, RemoteEmbedder) else "hybrid_rerank"
        self.chunk_vecs = self.embedder.encode([c.text for c in self.chunks])
        self.guide_vecs = {g.id: v for g, v in zip(self.guides, self.embedder.encode([f"{g.title}. {g.text}" for g in self.guides]))}
        self.title_stems = {g.id: set(stems(g.title)) for g in self.guides}
        self.body_stems = {g.id: set(stems(g.title + " " + g.text)) for g in self.guides}
        self.cross_encoder = CrossEncoderReranker(settings)   # loaded on first use of mode "hybrid_ce"

    # ---- query side -------------------------------------------------------------------------
    def qvec(self, query):
        """The query's vector. If the embedding endpoint fails mid-session (an HTTP error after its retries, the network
        dropped), switch to the local LSA vectors for the rest of the session instead of failing the customer's answer."""
        try:
            return self.embedder.encode([query], query=True)[0]
        except Exception as error:
            if not isinstance(self.embedder, RemoteEmbedder):
                raise
            print(f"[retrieval] embedding endpoint failed at query time ({type(error).__name__}: {error}); switching to local LSA vectors")
            log_error("embedding_fallback", f"at query time: {type(error).__name__}: {error}", source="retrieval")
            self.embedder = LocalEmbedder([f"{g.title}. {g.text}" for g in self.guides])
            self.chunk_vecs = self.embedder.encode([c.text for c in self.chunks])
            self.guide_vecs = {g.id: v for g, v in zip(self.guides, self.embedder.encode([f"{g.title}. {g.text}" for g in self.guides]))}
            if self.auto_mode:
                self.settings.retrieval_mode = "hybrid_rerank"   # the best mode measured for the local vectors
            return self.embedder.encode([query], query=True)[0]

    @staticmethod
    def expand(query):
        """Customer words the guides don't use: 'block' or 'hotlist' a card is what the guides call locking or reporting it."""
        if re.search(r"\b(?:block|hotlist|hot-list|cancel)\b", query, re.I) and re.search(r"\bcards?\b", query, re.I) \
                and not re.search(r"\b(?:unblock|blocked|unfreeze|credit)\b", query, re.I):
            query += " lock report lost stolen"
        if re.search(r"\bfd\b", query, re.I):
            query += " fixed deposit"
        if re.search(r"\bcheque ?books?\b", query, re.I) and re.search(r"\b(?:apply|order|request|new|get|issue)\b", query, re.I) \
                and not re.search(r"\b(?:lost|stolen|missing|misplaced)\b", query, re.I):   # the guides spell it "checkbook"
            query += " order new checkbook"
        return query

    def query_terms(self, query):
        """v1 normalisation plus single-edit typo correction against the corpus vocabulary."""
        out = []
        for token in words(query):
            if token in self.vocabulary:
                out.append(token)
            elif len(token) >= 5:
                fixes = [w for w in self.vocabulary if w[0] == token[0] and one_edit_away(token, w)]
                if len(fixes) == 1:
                    out.append(fixes[0])
        return list(dict.fromkeys(out))

    def _to_guides(self, chunk_scores):
        best = {}
        for idx, score in enumerate(chunk_scores):
            gid = self.chunks[idx].guide_id
            if gid not in best or score > best[gid][0]:
                best[gid] = (float(score), idx)
        return sorted(((s, gid, idx) for gid, (s, idx) in best.items()), reverse=True)

    def bm25_rank(self, query):
        terms = self.query_terms(query)
        if not terms:
            return []
        return [r for r in self._to_guides(self.bm25.get_scores(terms)) if r[0] > 0]

    def dense_rank(self, query):
        q = self.qvec(query)
        return self._to_guides(self.chunk_vecs @ q)

    def rerank_features(self, query, gid, rrf_norm, qvec=None):
        q = set(stems(" ".join(self.query_terms(query)) or query))
        if not q:
            return {"title": 0.0, "body": 0.0, "bigram": 0.0, "dense": 0.0, "fusion": rrf_norm, "score": 0.0}
        g = self.corpus.guides[gid]
        title_cov = len(q & self.title_stems[gid]) / len(q)
        body_cov = len(q & self.body_stems[gid]) / len(q)
        qs = stems(query)
        bigrams = {(a, b) for a, b in zip(qs, qs[1:])}
        gs = stems(g.title + " " + g.text)
        gb = {(a, b) for a, b in zip(gs, gs[1:])}
        bigram = len(bigrams & gb) / len(bigrams) if bigrams else 0.0
        qvec = self.qvec(query) if qvec is None else qvec
        dense = float(self.guide_vecs[gid] @ qvec)
        score = 0.34 * title_cov + 0.2 * body_cov + 0.14 * bigram + 0.2 * max(dense, 0) + 0.12 * rrf_norm
        return {"title": round(title_cov, 3), "body": round(body_cov, 3), "bigram": round(bigram, 3),
                "dense": round(dense, 3), "fusion": round(rrf_norm, 3), "score": round(score, 4)}

    def search(self, query, mode=None, k=None, topic=None, explain=False, audience="customer", gate=True):
        """audience='customer' hides the internal operations library (runbooks, postmortems); 'engineer' sees everything."""
        mode = mode or self.settings.retrieval_mode
        k = k or self.settings.top_k
        query = self.expand(query)
        stages = {}
        bm = self.bm25_rank(query) if mode != "dense" else []
        dn = self.dense_rank(query) if mode != "bm25" else []
        if audience != "engineer":
            bm = [r for r in bm if self.corpus.guides[r[1]].audience == "customer"]
            dn = [r for r in dn if self.corpus.guides[r[1]].audience == "customer"]
        if topic:
            bm = [r for r in bm if self.corpus.guides[r[1]].topic.lower() == topic.lower()]
            dn = [r for r in dn if self.corpus.guides[r[1]].topic.lower() == topic.lower()]
        stages["bm25"] = [(gid, round(s, 3)) for s, gid, _ in bm[:10]]
        stages["dense"] = [(gid, round(s, 3)) for s, gid, _ in dn[:10]]
        chunk_of = {}
        if mode == "bm25":
            ranked = [(s, gid) for s, gid, _ in bm]
            chunk_of = {gid: idx for _, gid, idx in bm}
        elif mode == "dense":
            ranked = [(s, gid) for s, gid, _ in dn]
            chunk_of = {gid: idx for _, gid, idx in dn}
        else:
            fused = {}
            for ranking in (bm[:50], dn[:50]):
                for rank, (_, gid, idx) in enumerate(ranking):
                    fused[gid] = fused.get(gid, 0) + 1 / (RRF_K + rank + 1)
                    chunk_of.setdefault(gid, idx)
            ranked = sorted(((s, gid) for gid, s in fused.items()), reverse=True)
            stages["hybrid"] = [(gid, round(s, 4)) for s, gid in ranked[:10]]
            if mode == "hybrid_ce" and ranked:
                if self.cross_encoder.available:
                    pool = [gid for _, gid in ranked[:CE_POOL]]
                    ce = self.cross_encoder.score(query, [f"{self.corpus.guides[gid].title}. {self.corpus.guides[gid].text}" for gid in pool])
                    ranked = sorted(((float(s), gid) for s, gid in zip(ce, pool)), reverse=True)
                    stages["cross_encoder"] = [(gid, round(s, 3)) for s, gid in ranked[:10]]
                else:
                    stages["rerank_fallback"] = f"cross-encoder unavailable, used the feature reranker ({self.cross_encoder.error})"
                    mode = "hybrid_rerank"
            if mode == "hybrid_rerank" and ranked:
                top = ranked[0][0]
                pool = ranked[:20]
                qvec = self.qvec(query)
                feats = {gid: self.rerank_features(query, gid, s / top, qvec) for s, gid in pool}
                ranked = sorted(((f["score"], gid) for gid, f in feats.items()), reverse=True)
                stages["rerank"] = [(gid, s) for s, gid in ranked[:10]]
                stages["features"] = {gid: feats[gid] for _, gid in ranked[:10]}
        if mode in ("dense", "hybrid_ce") and ranked and gate:
            # dense (or the cross-encoder) decides the order; the feature score is still the confidence / answerability
            # signal, so the agent's thresholds mean the same thing in every mode
            qvec = self.qvec(query)
            if mode == "dense":
                top = ranked[0][0] or 1.0
                norm = {gid: s / top for s, gid in ranked[:k]}
            else:   # the fusion feature is the RRF score, not the cross-encoder logit
                top = max(fused.values())
                norm = {gid: fused[gid] / top for _, gid in ranked[:k]}
            ranked = [(self.rerank_features(query, gid, norm[gid], qvec)["score"], gid) for _, gid in ranked[:k]]
        hits = []
        for score, gid in ranked[:k]:
            g = self.corpus.guides[gid]
            idx = chunk_of.get(gid)
            hits.append({"guide_id": gid, "title": g.title, "topic": g.topic, "score": round(float(score), 4),
                         "chunk": self.chunks[idx].text if idx is not None else g.text})
        if explain:
            return hits, stages
        return hits

    def relevance(self, query, gid):
        """Reranker score of one guide for a query, used as the answerability / confidence signal."""
        return self.rerank_features(self.expand(query), gid, 0.0)["score"]


def recall_at_k(ranked_ids, gold_ids, k):
    if not gold_ids:
        return None
    return len(set(ranked_ids[:k]) & set(gold_ids)) / len(set(gold_ids))


def mrr(ranked_ids, gold_ids):
    for rank, gid in enumerate(ranked_ids, 1):
        if gid in gold_ids:
            return 1 / rank
    return 0.0


def ndcg_at_k(ranked_ids, gold_ids, k):
    dcg = sum(1 / math.log2(i + 2) for i, gid in enumerate(ranked_ids[:k]) if gid in gold_ids)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(gold_ids))))
    return dcg / ideal if ideal else 0.0
