"""Search backends.

Each backend has one method, ``search(question, k)``, which returns a list of
passages: ``{"text", "source", "section", "score"}``.

- ``keyword`` (default): BM25 word matching. Runs offline with no API key.
- ``faiss``: local vector search. Needs an embedding model.
- ``azure_search``: queries an Azure AI Search index you already have.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from typing import Protocol

INDEX_DIR = Path(__file__).resolve().parent / "index"

STOPWORDS = frozenset(
    "a an and are as at be by can do does for from has have how i in is it its "
    "may of on or our that the their they this to was we what when where which "
    "who why will with you your".split()
)


class IndexNotFoundError(RuntimeError):
    """The index has not been built yet, or was built for another backend."""


class Retriever(Protocol):
    def search(self, question: str, k: int = 5) -> list[dict]: ...


def tokenize(text: str) -> list[str]:
    """Lowercase words, with common words removed and simple plurals trimmed."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in words
        if w not in STOPWORDS
    ]


def load_meta(index_dir: Path) -> dict:
    path = index_dir / "meta.json"
    if not path.exists():
        raise IndexNotFoundError("No index found. Run `python ingest.py` first.")
    return json.loads(path.read_text(encoding="utf-8"))


class KeywordRetriever:
    """BM25 ranking over the ingested passages."""

    def __init__(self, docs: list[dict], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        self.counts = [
            Counter(tokenize(f"{d.get('section', '')} {d['text']}")) for d in docs
        ]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.avg_length = (sum(self.lengths) / len(docs)) if docs else 0.0
        self.doc_freq = Counter(term for c in self.counts for term in c)

    def _score(self, terms: list[str], i: int) -> float:
        score = 0.0
        for term in terms:
            tf = self.counts[i][term]
            if not tf:
                continue
            df = self.doc_freq[term]
            idf = math.log(1 + (len(self.docs) - df + 0.5) / (df + 0.5))
            norm = 1 - self.b + self.b * self.lengths[i] / self.avg_length
            score += idf * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        return score

    def search(self, question: str, k: int = 5) -> list[dict]:
        terms = list(dict.fromkeys(tokenize(question)))
        scored = [(self._score(terms, i), i) for i in range(len(self.docs))]
        best = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))
        return [{**self.docs[i], "score": round(s, 4)} for s, i in best[:k]]


class FaissRetriever:
    """Cosine similarity over embeddings stored in a local FAISS index."""

    def __init__(self, index_dir: Path = INDEX_DIR):
        import faiss

        meta = load_meta(index_dir)
        path = index_dir / "faiss.index"
        if not meta.get("embedding_model") or not path.exists():
            raise IndexNotFoundError(
                "This index has no embeddings. Run `python ingest.py --backend faiss`."
            )
        self.docs = meta["docs"]
        self.embedding_model = meta["embedding_model"]
        self.index = faiss.read_index(str(path))

    def search(self, question: str, k: int = 5) -> list[dict]:
        import faiss
        import numpy as np

        from llm import embed_texts

        # Use the model the index was built with, whatever .env says today.
        query = np.array(
            embed_texts([question], model=self.embedding_model), dtype="float32"
        )
        faiss.normalize_L2(query)
        scores, ids = self.index.search(query, min(k, len(self.docs)))
        return [
            {**self.docs[i], "score": round(float(s), 4)}
            for s, i in zip(scores[0], ids[0])
            if i >= 0
        ]


class AzureSearchRetriever:
    """Keyword queries against an existing Azure AI Search index.

    ``ingest.py`` does not create or fill this index. Field names default to
    ``text`` and ``source``.
    """

    def __init__(self, client=None):
        self.text_field = os.getenv("AZURE_SEARCH_TEXT_FIELD") or "text"
        self.source_field = os.getenv("AZURE_SEARCH_SOURCE_FIELD") or "source"
        self.client = client or self._build_client()

    @staticmethod
    def _build_client():
        from azure.search.documents import SearchClient

        endpoint = os.getenv("AZURE_SEARCH_ENDPOINT")
        index_name = os.getenv("AZURE_SEARCH_INDEX")
        if not endpoint or not index_name:
            raise RuntimeError("Set AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_INDEX.")

        key = os.getenv("AZURE_SEARCH_KEY")
        if key:
            from azure.core.credentials import AzureKeyCredential

            return SearchClient(endpoint, index_name, AzureKeyCredential(key))

        # No key: sign in with a managed identity or the developer's own login.
        from azure.identity import DefaultAzureCredential

        audience = os.getenv("AZURE_SEARCH_AUDIENCE")
        extra = {"audience": audience} if audience else {}
        return SearchClient(endpoint, index_name, DefaultAzureCredential(), **extra)

    def search(self, question: str, k: int = 5) -> list[dict]:
        results = self.client.search(search_text=question, top=k)
        return [
            {
                "text": r.get(self.text_field) or "",
                "source": r.get(self.source_field) or "unknown",
                "section": "",
                "score": round(float(r.get("@search.score") or 0.0), 4),
            }
            for r in results
        ]


def get_retriever(name: str | None = None, index_dir: Path = INDEX_DIR) -> Retriever:
    name = (name or os.getenv("RETRIEVER") or "keyword").strip().lower()
    if name == "keyword":
        return KeywordRetriever(load_meta(index_dir)["docs"])
    if name == "faiss":
        return FaissRetriever(index_dir)
    if name == "azure_search":
        return AzureSearchRetriever()
    raise ValueError(
        f"Unknown RETRIEVER {name!r}. Use keyword, faiss, or azure_search."
    )
