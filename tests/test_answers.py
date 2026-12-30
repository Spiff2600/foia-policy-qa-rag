from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openai import OpenAIError

import app as app_module
import llm
from retrievers import IndexNotFoundError, get_retriever

PASSAGES = [
    {"text": "20 days", "source": "a.md", "section": "Limit", "score": 2.0},
    {"text": "90 days", "source": "b.md", "section": "Appeal", "score": 1.0},
]


class FakeModel:
    """Stands in for the OpenAI client and records what it was sent."""

    def __init__(self, answer):
        self.sent = None
        self.answer = answer
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.sent = kwargs
        message = SimpleNamespace(content=self.answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def api(index_dir, monkeypatch):
    retriever = get_retriever("keyword", index_dir)
    monkeypatch.setattr(app_module, "current_retriever", lambda: retriever)
    return TestClient(app_module.app)


def test_no_passages_means_no_model_call():
    model = FakeModel("should not be used")
    result = llm.answer_with_citations("q", [], client=model)
    assert result["mode"] == "no_match" and model.sent is None


def test_marks_which_passages_were_cited():
    model = FakeModel("You have 90 days [2].")
    result = llm.answer_with_citations("q", PASSAGES, client=model)
    assert [c["cited"] for c in result["citations"]] == [False, True]
    assert result["warnings"] == []
    assert "[2] (b.md) 90 days" in model.sent["messages"][1]["content"]


@pytest.mark.parametrize(
    "answer, warning",
    [("It is 20 days.", "doesn't cite"), ("See [1] and [7].", "[7]")],
)
def test_warns_about_missing_or_made_up_citations(answer, warning):
    result = llm.answer_with_citations("q", PASSAGES, client=FakeModel(answer))
    assert any(warning in w for w in result["warnings"])


def test_blank_base_url_uses_the_default(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    assert str(llm.get_client().base_url).startswith("https://api.openai.com/")


def test_azure_key_and_address_are_used(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://x.openai.azure.com/openai/v1/")
    client = llm.get_client()
    assert client.api_key == "azure-test"
    assert str(client.base_url) == "https://x.openai.azure.com/openai/v1/"


def test_api_works_without_a_key(api):
    body = api.post("/ask", json={"question": "How long do I have to appeal?"}).json()
    assert body["mode"] == "search_only"
    assert body["citations"][0]["section"] == "Appeals"


def test_api_rejects_an_empty_question(api):
    assert api.post("/ask", json={"question": ""}).status_code == 422


def test_api_explains_a_missing_index(monkeypatch):
    def missing():
        raise IndexNotFoundError("Run `python ingest.py` first.")

    monkeypatch.setattr(app_module, "current_retriever", missing)
    response = TestClient(app_module.app).post("/ask", json={"question": "hi"})
    assert response.status_code == 503 and "ingest.py" in response.json()["detail"]


def test_api_hides_provider_errors(api, monkeypatch):
    def fail(*_):
        raise OpenAIError("secret detail")

    monkeypatch.setattr(app_module, "answer_with_citations", fail)
    response = api.post("/ask", json={"question": "appeal"})
    assert response.status_code == 502 and "secret" not in response.text
