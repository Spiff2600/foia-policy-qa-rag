"""A caller never receives a passage outside their groups, on any backend."""

import json

import pytest

import llm
from conftest import (
    DEMO_CALLERS,
    LABELS,
    ROOT,
    FakeSearchClient,
    fake_embed,
    readable_sources,
)
from identity import demo_caller
from ingest import build_index
from retrievers import AzureSearchRetriever, KeywordRetriever, get_retriever

BACKENDS = ["keyword", "faiss", "azure_search"]
GOLDEN = json.loads((ROOT / "eval" / "golden.json").read_text(encoding="utf-8"))


def read_docs(index_dir):
    return json.loads((index_dir / "meta.json").read_text(encoding="utf-8"))["docs"]


def make_retriever(backend, data_dir, index_dir, monkeypatch):
    monkeypatch.setattr(llm, "embed_texts", fake_embed)
    build_index(data_dir, index_dir, "faiss" if backend == "faiss" else "keyword")
    if backend == "azure_search":
        return AzureSearchRetriever(FakeSearchClient(read_docs(index_dir)))
    return get_retriever(backend, index_dir)


@pytest.fixture(params=BACKENDS)
def retriever(request, tmp_path, monkeypatch):
    return make_retriever(request.param, ROOT / "data", tmp_path / "ix", monkeypatch)


def probes(index_dir_docs):
    """Every golden question, plus every passage's own text as a question."""
    return [g["question"] for g in GOLDEN] + [d["text"] for d in index_dir_docs]


def test_no_caller_receives_a_passage_outside_their_groups(retriever, index_dir):
    questions = probes(read_docs(index_dir))
    seen = 0
    for name in DEMO_CALLERS:
        caller = demo_caller(name)
        allowed = readable_sources(caller.groups)
        for question in questions:
            for passage in retriever.search(question, caller.groups, k=50):
                seen += 1
                assert passage["source"] in allowed, (name, passage["passage_id"])
    assert seen > 0


def test_the_right_caller_does_receive_the_restricted_passage(retriever):
    counsel, analyst = demo_caller("counsel.demo"), demo_caller("analyst.demo")
    question = "When a request is in litigation, counsel issues a litigation hold."
    wanted = "example-agency-litigation-guidance.md"
    assert wanted in {p["source"] for p in retriever.search(question, counsel.groups)}
    assert wanted not in {
        p["source"] for p in retriever.search(question, analyst.groups)
    }


def test_results_do_not_carry_the_label(retriever):
    found = retriever.search("litigation hold", demo_caller("counsel.demo").groups)
    assert found and all("groups" not in p and "group_ids" not in p for p in found)


def test_a_caller_with_no_groups_gets_nothing(retriever):
    assert retriever.search("litigation hold records request", frozenset()) == []


def test_groups_are_required_and_checked(retriever):
    with pytest.raises(TypeError):
        retriever.search("litigation hold")
    with pytest.raises(ValueError):
        retriever.search("litigation hold", ["x') or (1 eq 1"])


def test_passages_with_a_broken_label_are_unreadable():
    docs = [
        {"passage_id": "a#1", "text": "badge policy", "source": "a", "section": ""},
        {"passage_id": "b#1", "text": "badge policy", "source": "b", "groups": []},
        {"passage_id": "c#1", "text": "badge policy", "source": "c", "groups": "staff"},
        {"passage_id": "d#1", "text": "badge policy", "source": "d", "groups": ["hr"]},
    ]
    # The single letters catch code that walks a string label character by character.
    found = KeywordRetriever(docs).search("badge policy", ["staff", "s", "t", "a", "f"])
    assert found == []
    found = KeywordRetriever(docs).search("badge policy", ["staff", "hr"])
    assert [p["passage_id"] for p in found] == ["d#1"]


def visible_only_copy(tmp_path, groups):
    """A copy of the sample folder that holds only what ``groups`` may read."""
    folder = tmp_path / "visible"
    folder.mkdir()
    keep = {s: label for s, label in LABELS.items() if set(label) & set(groups)}
    for source in keep:
        (folder / source).write_text(
            (ROOT / "data" / source).read_text(encoding="utf-8"), encoding="utf-8"
        )
    (folder / "access.json").write_text(
        json.dumps({"documents": keep}), encoding="utf-8"
    )
    return folder


@pytest.mark.parametrize("backend", ["keyword", "faiss"])
@pytest.mark.parametrize("name", DEMO_CALLERS)
def test_hidden_documents_change_nothing_the_caller_sees(
    backend, name, tmp_path, monkeypatch
):
    """Same passages, order and scores as if the hidden documents did not exist.

    This is the check that rules out leaks through scores and ranking. It is not
    run for Azure AI Search, where the service computes the scores (see
    docs/threat-model.md).
    """
    caller = demo_caller(name)
    full = make_retriever(backend, ROOT / "data", tmp_path / "full", monkeypatch)
    folder = visible_only_copy(tmp_path, caller.groups)
    trimmed = make_retriever(backend, folder, tmp_path / "trimmed", monkeypatch)
    for item in GOLDEN:
        question = item["question"]
        assert full.search(question, caller.groups, k=50) == trimmed.search(
            question, caller.groups, k=50
        )


def test_azure_search_sends_the_filter_and_limits_the_fields(index_dir):
    client = FakeSearchClient(read_docs(index_dir))
    groups = demo_caller("counsel.demo").groups
    AzureSearchRetriever(client).search("litigation hold", groups, k=3)
    assert client.calls == [
        {
            "filter": "group_ids/any(g:search.in(g, 'legal,public,staff', ','))",
            "select": ["id", "text", "source"],
            "top": 3,
        }
    ]


def test_azure_search_does_not_call_the_service_for_no_groups(index_dir):
    client = FakeSearchClient(read_docs(index_dir))
    assert AzureSearchRetriever(client).search("litigation", frozenset()) == []
    assert client.calls == []


def test_azure_search_does_not_pass_the_service_score_on(index_dir):
    # The service computes scores from statistics that include documents the
    # filter removed, so the number is kept away from the caller.
    client = FakeSearchClient(read_docs(index_dir))
    found = AzureSearchRetriever(client).search("litigation", frozenset({"legal"}))
    assert found and all(p["score"] is None for p in found)
