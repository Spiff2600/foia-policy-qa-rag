"""Search backends.

Each backend has one method, ``search(question, groups, k)``. ``groups`` is the
caller's group list and it has no default: there is no way to search without
saying who is asking. The method returns passages the caller may read and
nothing else: ``{"passage_id", "text", "source", "section", "score"}``. The
access label is not part of the result.

- ``keyword`` (default): BM25 word matching. Runs offline with no API key.
- ``faiss``: local vector search. Needs an embedding model.
- ``azure_search``: queries an Azure AI Search index you already have.

Trimming happens inside each backend, before ranking. The local backends rank
only the readable passages. Azure AI Search gets the rule as a filter.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from access import azure_security_filter, can_read, normalize_groups

INDEX_DIR = Path(__file__).resolve().parent / "index"
INDEX_FORMAT = 2  # must match ingest.INDEX_FORMAT
MIN_COVERAGE = 0.2  # keyword search: the no-answer cut-off (see KeywordRetriever)
MAX_VIEWS = 256  # keyword search: how many group sets to keep statistics for

STOPWORDS = frozenset(
    "a an and are as at be by can do does for from has have how i in is it its "
    "may of on or our that the their they this to was we what when where which "
    "who why will with you your".split()
)


class IndexNotFoundError(RuntimeError):
    """The index has not been built yet, or was built for another backend."""


class Retriever(Protocol):
    def search(
        self, question: str, groups: Iterable[str], k: int = 5
    ) -> list[dict]: ...


def public_fields(doc: dict, score: float | None) -> dict:
    """What a caller gets for one passage. The access label stays behind."""
    return {
        "passage_id": doc.get("passage_id") or "",
        "text": doc["text"],
        "source": doc.get("source") or "unknown",
        "section": doc.get("section") or "",
        "score": score,
    }


def stem(word: str) -> str:
    """A light suffix stripper, so "expedite" and "expedited" match.

    It handles plurals, -ed, -ing, -ion after s or t, a final e and a final y.
    It is not a full stemmer. It misses irregular forms ("withheld") and related
    nouns ("decision"), and it can merge unrelated words that share a stem.
    """
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            # stopped -> stopp -> stop, but keep "process", "appeal", "buzz"
            if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    if word.endswith("ion") and len(word) > 5 and word[-4] in "st":
        word = word[:-3]
    if word.endswith("e") and len(word) > 4:
        word = word[:-1]
    if word.endswith("y") and len(word) > 3:
        word = word[:-1] + "i"
    return word


def tokenize(text: str, stem_words: bool = True) -> list[str]:
    """Lowercase words with common words removed, then stemmed.

    With ``stem_words=False`` only simple plurals are trimmed. That is how this
    project matched words before the stemmer, and ``evaluate.py --compare`` uses
    it to measure the difference.
    """
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]
    if stem_words:
        return [stem(w) for w in words]
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in words
    ]


def load_meta(index_dir: Path) -> dict:
    path = index_dir / "meta.json"
    if not path.exists():
        raise IndexNotFoundError("No index found. Run `python ingest.py` first.")
    meta = json.loads(path.read_text(encoding="utf-8"))
    if meta.get("format") != INDEX_FORMAT:
        raise IndexNotFoundError(
            "This index was built by an older version and has no access labels. "
            "Run `python ingest.py` again."
        )
    return meta


class KeywordRetriever:
    """BM25 ranking over the passages the caller may read.

    The statistics BM25 needs (how many passages hold a word, the average
    length) are counted over the readable passages only. A caller's results,
    order and scores are then the same as if the hidden passages did not exist.

    ``min_coverage`` is the no-answer cut-off. Each word in the question has a
    weight: rare words weigh more, and a word found in no readable passage
    weighs the most. A passage is returned only when the question words it holds
    carry at least this share of the total weight. Below it the passage shares a
    stray word with the question and is not an answer.
    """

    def __init__(
        self,
        docs: list[dict],
        k1: float = 1.5,
        b: float = 0.75,
        stem_words: bool = True,
        min_coverage: float = MIN_COVERAGE,
    ):
        self.docs = docs
        self.k1, self.b = k1, b
        self.stem_words, self.min_coverage = stem_words, min_coverage
        self.counts = [
            Counter(tokenize(f"{d.get('section', '')} {d['text']}", stem_words))
            for d in docs
        ]
        self.lengths = [sum(c.values()) for c in self.counts]
        self._views: dict[frozenset[str], tuple[list[int], Counter, float]] = {}

    def _view(self, groups: frozenset[str]) -> tuple[list[int], Counter, float]:
        """The readable passages for these groups, and their statistics."""
        if groups not in self._views:
            if len(self._views) >= MAX_VIEWS:
                self._views.clear()
            visible = [
                i for i, d in enumerate(self.docs) if can_read(d.get("groups"), groups)
            ]
            doc_freq = Counter(term for i in visible for term in self.counts[i])
            total = sum(self.lengths[i] for i in visible)
            avg_length = (total / len(visible)) if visible else 0.0
            self._views[groups] = (visible, doc_freq, avg_length)
        return self._views[groups]

    def ranked(self, question: str, groups: Iterable[str]) -> list[tuple]:
        """(score, coverage, passage number) for each readable match, best first."""
        visible, doc_freq, avg_length = self._view(normalize_groups(groups))
        terms = list(dict.fromkeys(tokenize(question, self.stem_words)))
        idf = {
            t: math.log(1 + (len(visible) - doc_freq[t] + 0.5) / (doc_freq[t] + 0.5))
            for t in terms
        }
        total_weight = sum(idf.values())
        scored = []
        for i in visible:
            score = matched_weight = 0.0
            for term in terms:
                tf = self.counts[i][term]
                if not tf:
                    continue
                norm = 1 - self.b + self.b * self.lengths[i] / avg_length
                score += idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * norm)
                matched_weight += idf[term]
            if score > 0:
                scored.append((score, matched_weight / total_weight, i))
        return sorted(scored, key=lambda s: (-s[0], s[2]))

    def search(self, question: str, groups: Iterable[str], k: int = 5) -> list[dict]:
        kept = [r for r in self.ranked(question, groups) if r[1] >= self.min_coverage]
        return [public_fields(self.docs[i], round(s, 4)) for s, _, i in kept[:k]]


class FaissRetriever:
    """Cosine similarity over embeddings stored in a local FAISS index.

    The index is searched with an id selector that holds only the readable
    passages, so a hidden passage is never a candidate.
    """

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

    def search(self, question: str, groups: Iterable[str], k: int = 5) -> list[dict]:
        import faiss
        import numpy as np

        from llm import embed_texts

        groups = normalize_groups(groups)
        visible = [
            i for i, d in enumerate(self.docs) if can_read(d.get("groups"), groups)
        ]
        if not visible:
            # Nothing to rank, so the question is not sent for embedding either.
            return []

        # Use the model the index was built with, whatever .env says today.
        query = np.array(
            embed_texts([question], model=self.embedding_model), dtype="float32"
        )
        faiss.normalize_L2(query)
        selector = faiss.IDSelectorBatch(np.array(visible, dtype="int64"))
        scores, ids = self.index.search(
            query, min(k, len(visible)), params=faiss.SearchParameters(sel=selector)
        )
        return [
            public_fields(self.docs[i], round(float(s), 4))
            for s, i in zip(scores[0], ids[0])
            # The second check costs nothing and does not rely on the selector.
            if i >= 0 and can_read(self.docs[i].get("groups"), groups)
        ]


class AzureSearchRetriever:
    """Keyword queries against an existing Azure AI Search index.

    ``ingest.py`` does not create or fill this index. Field names default to
    ``id``, ``text``, ``source`` and ``group_ids``. The index must hold the
    readers of each passage in the groups field, as a filterable
    ``Collection(Edm.String)``. Every query carries a security filter built from
    the caller's groups (see ``access.azure_security_filter``).

    The service score is not passed on. Azure AI Search computes it from
    statistics that include the documents a filter removed, so the number can
    tell a caller something about text they cannot read. See
    docs/threat-model.md.
    """

    def __init__(self, client=None):
        self.id_field = os.getenv("AZURE_SEARCH_ID_FIELD") or "id"
        self.text_field = os.getenv("AZURE_SEARCH_TEXT_FIELD") or "text"
        self.source_field = os.getenv("AZURE_SEARCH_SOURCE_FIELD") or "source"
        self.groups_field = os.getenv("AZURE_SEARCH_GROUPS_FIELD") or "group_ids"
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

    def search(self, question: str, groups: Iterable[str], k: int = 5) -> list[dict]:
        security_filter = azure_security_filter(
            self.groups_field, normalize_groups(groups)
        )
        if security_filter is None:
            return []
        results = self.client.search(
            search_text=question,
            top=k,
            filter=security_filter,
            # Ask only for the fields we return, so the label never comes back.
            select=[self.id_field, self.text_field, self.source_field],
        )
        return [
            public_fields(
                {
                    "passage_id": str(r.get(self.id_field) or ""),
                    "text": r.get(self.text_field) or "",
                    "source": r.get(self.source_field),
                },
                None,
            )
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
