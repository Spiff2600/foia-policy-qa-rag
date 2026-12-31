import json

import pytest

import llm
from conftest import LABELS, ROOT, fake_embed
from evaluate import evaluate
from ingest import build_index
from retrievers import (
    AzureSearchRetriever,
    IndexNotFoundError,
    get_retriever,
)

PUBLIC = frozenset({"public"})


def test_keyword_search_meets_the_golden_set(index_dir):
    golden = json.loads((ROOT / "eval" / "golden.json").read_text(encoding="utf-8"))
    result = evaluate(get_retriever("keyword", index_dir), golden, k=3, labels=LABELS)
    # The known misses are listed in the README. The test fails if anything else
    # starts to miss, or if one of these starts to pass and the README is stale.
    assert result["misses"] == ["P08"]
    assert result["wrong_refusals"] == ["N07", "N08"]
    assert result["permission_failures"] == []
    assert result["leaked_passages"] == 0


def test_unrelated_question_finds_nothing(index_dir):
    assert get_retriever("keyword", index_dir).search("volcano pizza", PUBLIC) == []


def test_a_stray_shared_word_is_not_an_answer(index_dir):
    # "Days" and "employee" appear in the corpus, but nothing answers this.
    question = "How many vacation days do new employees earn?"
    hr = frozenset({"public", "staff", "hr"})
    assert get_retriever("keyword", index_dir).search(question, hr) == []


def test_missing_index_says_what_to_run(tmp_path):
    with pytest.raises(IndexNotFoundError, match="ingest.py"):
        get_retriever("keyword", tmp_path)


def test_an_index_without_labels_is_refused(tmp_path):
    old = {"embedding_model": None, "docs": [{"text": "x", "source": "a.md"}]}
    (tmp_path / "meta.json").write_text(json.dumps(old), encoding="utf-8")
    with pytest.raises(IndexNotFoundError, match="older version"):
        get_retriever("keyword", tmp_path)


def test_unknown_backend_is_rejected(index_dir):
    with pytest.raises(ValueError, match="azure_search"):
        get_retriever("typo", index_dir)


def test_faiss_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "embed_texts", fake_embed)
    build_index(ROOT / "data", tmp_path, "faiss")
    top = get_retriever("faiss", tmp_path).search("How do I appeal?", PUBLIC, k=1)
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
    monkeypatch.setenv("AZURE_SEARCH_ID_FIELD", "chunk_id")
    monkeypatch.setenv("AZURE_SEARCH_GROUPS_FIELD", "readers")

    class FakeClient:
        def search(self, search_text, top, filter, select):
            assert (search_text, top) == ("appeal", 2)
            assert filter == "readers/any(g:search.in(g, 'public', ','))"
            assert select == ["chunk_id", "content", "source"]
            return [
                {
                    "chunk_id": "a-7",
                    "content": "Text",
                    "source": "a.pdf",
                    "@search.score": 1.5,
                }
            ]

    found = AzureSearchRetriever(FakeClient()).search("appeal", PUBLIC, k=2)
    assert found == [
        {
            "passage_id": "a-7",
            "text": "Text",
            "source": "a.pdf",
            "section": "",
            "score": None,
        }
    ]
