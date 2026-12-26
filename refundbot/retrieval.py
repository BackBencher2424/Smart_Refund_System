"""Hybrid retriever: BM25 + TF-IDF (always on, zero downloads) fused with optional
dense embeddings and an optional reranker, all reached through LiteLLM."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Optional

import numpy as np
from rank_bm25 import BM25Okapi

from .config import Settings, get_settings
from .corpus import load_corpus
from .schemas import Chunk, RetrievedChunk

log = logging.getLogger(__name__)
_TOKEN = re.compile(r"[a-z0-9]+")
RRF_K = 60  # reciprocal-rank-fusion constant


_STOP = set("a an and are as at be by can for from has have i if in is it its me my of on or that the this "
            "to was were will with you your do does did not".split())


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class Tfidf:
    """Minimal TF-IDF (unigrams + bigrams, sublinear tf, smoothed idf, L2-normalised).
    Pure NumPy, so the API bundle doesn't need scikit-learn/SciPy (~145 MB)."""

    def __init__(self, texts: list[str]):
        docs = [self._terms(t) for t in texts]
        self.vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        df = np.zeros(len(self.vocab))
        for d in docs:
            for t in set(d):
                df[self.vocab[t]] += 1
        self.idf = np.log((1 + len(docs)) / (1 + df)) + 1
        self.matrix = np.vstack([self._vec(d) for d in docs])

    @staticmethod
    def _terms(text: str) -> list[str]:
        toks = [t for t in tokenize(text) if t not in _STOP]
        return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]

    def _vec(self, terms: list[str]) -> np.ndarray:
        v = np.zeros(len(self.vocab))
        for t in terms:
            i = self.vocab.get(t)
            if i is not None:
                v[i] += 1
        v = np.where(v > 0, 1 + np.log(np.maximum(v, 1)), 0) * self.idf
        n = np.linalg.norm(v)
        return v / n if n else v

    def scores(self, query: str) -> np.ndarray:
        return self.matrix @ self._vec(self._terms(query))


class HybridRetriever:
    def __init__(self, chunks: list[Chunk], settings: Optional[Settings] = None):
        self.s = settings or get_settings()
        self.chunks = chunks
        texts = [c.text for c in chunks]
        self.bm25 = BM25Okapi([tokenize(t) for t in texts])
        self.tfidf = Tfidf(texts)
        self.dense: Optional[np.ndarray] = None
        self._chroma = None
        if self.s.embedding_model:
            try:
                self._build_dense(texts)
            except Exception as exc:  # never let an optional backend break the app
                log.warning("Dense embeddings disabled (%s): %s", self.s.embedding_model, exc)
                self.dense = None

    # ------------------------------------------------------------------ dense
    def _embed(self, texts: list[str]) -> np.ndarray:
        import litellm

        resp = litellm.embedding(model=self.s.embedding_model, input=texts)
        vecs = np.array([d["embedding"] for d in resp.data], dtype=np.float32)
        return vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)

    def _build_dense(self, texts: list[str]) -> None:
        key = hashlib.sha1((self.s.embedding_model + "".join(texts)).encode()).hexdigest()[:16]
        if self.s.vector_store == "chroma":
            import chromadb

            client = chromadb.PersistentClient(path=str(self.s.chroma_dir))
            col = client.get_or_create_collection(f"policies_{key}", metadata={"hnsw:space": "cosine"})
            if col.count() != len(texts):
                col.upsert(
                    ids=[c.chunk_id for c in self.chunks],
                    embeddings=self._embed(texts).tolist(),
                    documents=texts,
                    metadatas=[{"retailer": c.retailer, "doc_id": c.doc_id} for c in self.chunks],
                )
            self._chroma = col
            self.dense = np.zeros((1, 1))  # marker: dense available
            return
        cache = Path(self.s.cache_dir) / f"emb_{key}.npy"
        if cache.exists():
            self.dense = np.load(cache)
        else:
            self.dense = self._embed(texts)
            cache.parent.mkdir(parents=True, exist_ok=True)
            np.save(cache, self.dense)

    def _dense_rank(self, query: str, n: int) -> list[int]:
        if self._chroma is not None:
            res = self._chroma.query(query_embeddings=self._embed([query]).tolist(), n_results=n)
            ids = res["ids"][0]
            index = {c.chunk_id: i for i, c in enumerate(self.chunks)}
            return [index[i] for i in ids if i in index]
        q = self._embed([query])[0]
        return list(np.argsort(-(self.dense @ q))[:n])

    # ----------------------------------------------------------------- search
    def search(self, query: str, k: Optional[int] = None, retailer: Optional[str] = None) -> list[RetrievedChunk]:
        k = k or self.s.top_k
        n = len(self.chunks)
        allowed = [
            i for i, c in enumerate(self.chunks)
            if not retailer or c.retailer.lower() == retailer.lower() or c.doc_id in ("ftc", "operator")
        ]
        allowed_set = set(allowed)

        bm = self.bm25.get_scores(tokenize(query))
        tf = self.tfidf.scores(query)
        rankings = [list(np.argsort(-bm)), list(np.argsort(-tf))]
        if self.dense is not None:
            try:
                rankings.append(self._dense_rank(query, n))
            except Exception as exc:
                log.warning("Dense search failed, using sparse only: %s", exc)

        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, idx in enumerate(r for r in ranking if r in allowed_set):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank + 1)
        # Drop chunks with zero lexical overlap unless dense search is on.
        if self.dense is None:
            fused = {i: s for i, s in fused.items() if bm[i] > 0 or tf[i] > 0}
        order = sorted(fused, key=fused.get, reverse=True)[: max(k * 3, k)]
        results = [RetrievedChunk(**self.chunks[i].model_dump(), score=round(fused[i], 5)) for i in order]

        if self.s.rerank_model and results:
            results = self._rerank(query, results)
        return results[:k]

    def _rerank(self, query: str, results: list[RetrievedChunk]) -> list[RetrievedChunk]:
        try:
            import litellm

            resp = litellm.rerank(model=self.s.rerank_model, query=query, documents=[r.text for r in results])
            order = [(r["index"], r["relevance_score"]) for r in resp.results]
            return [results[i].model_copy(update={"score": round(float(s), 5)}) for i, s in order]
        except Exception as exc:
            log.warning("Rerank failed, keeping fused order: %s", exc)
            return results

    def describe(self) -> dict:
        return {
            "chunks": len(self.chunks),
            "sparse": ["bm25", "tfidf"],
            "dense": self.s.embedding_model or None,
            "vector_store": self.s.vector_store if self.s.embedding_model else None,
            "reranker": self.s.rerank_model or None,
        }


_RETRIEVER: Optional[HybridRetriever] = None


def get_retriever() -> HybridRetriever:
    global _RETRIEVER
    if _RETRIEVER is None:
        s = get_settings()
        _RETRIEVER = HybridRetriever(load_corpus(s.policy_dir), s)
    return _RETRIEVER


def corpus_summary() -> str:
    r = get_retriever()
    return json.dumps(r.describe())
