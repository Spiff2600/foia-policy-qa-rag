import json
from pathlib import Path

import pytest

import llm
from evaluate import evaluate
from ingest import build_index
from retrievers import (
    AzureSearchRetriever,
    IndexNotFoundError,
    get_retriever,
)

ROOT = Path(__file__).resolve().parent.parent


def fake_embed(texts, model=None):
    """A tiny stand-in for an embedding model: counts of a few words."""
    words = ["appeal", "weekend", "trade", "redaction", "intake"]
    return [[t.lower().count(w) + 0.01 for w in words] for t in texts]


def test_keyword_search_meets_the_golden_set(index_dir):
    golden = json.loads((ROOT / "eval" / "golden.json").read_text(encoding="utf-8"))
    result = evaluate(get_retriever("keyword", index_dir), golden, k=3)
    # Word matching doesn't link "expedite" to "expedited". This is a known limit
    # (see the README), so the test fails only if something else starts to miss.
    assert result["misses"] == [
        "How fast must an agency rule on a request to expedite?"
    ]


def test_unrelated_question_finds_nothing(index_dir):
    assert get_retriever("keyword", index_dir).search("volcano pizza") == []


def test_missing_index_says_what_to_run(tmp_path):
    with pytest.raises(IndexNotFoundError, match="ingest.py"):
        get_retriever("keyword", tmp_path)


def test_unknown_backend_is_rejected(index_dir):
    with pytest.raises(ValueError, match="azure_search"):
        get_retriever("typo", index_dir)


def test_faiss_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "embed_texts", fake_embed)
    build_index(ROOT / "data", tmp_path, "faiss")
    top = get_retriever("faiss", tmp_path).search("How do I appeal?", k=1)
    assert top[0]["section"] == "Appeals"


def test_faiss_needs_an_index_with_embeddings(index_dir):
    with pytest.raises(IndexNotFoundError, match="--backend faiss"):
        get_retriever("faiss", index_dir)


def test_rebuilding_for_keyword_removes_old_vectors(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "embed_texts", fake_embed)
    build_index(ROOT / "data", tmp_path, "faiss")
    build_index(ROOT / "data", tmp_path, "keyword")
    assert not (tmp_path / "faiss.index").exists()


def test_azure_search_maps_fields(monkeypatch):
    monkeypatch.setenv("AZURE_SEARCH_TEXT_FIELD", "content")

    class FakeClient:
        def search(self, search_text, top):
            assert (search_text, top) == ("appeal", 2)
            return [{"content": "Text", "source": "a.pdf", "@search.score": 1.5}]

    found = AzureSearchRetriever(FakeClient()).search("appeal", k=2)
    assert found == [{"text": "Text", "source": "a.pdf", "section": "", "score": 1.5}]
