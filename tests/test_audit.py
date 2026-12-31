import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from openai import OpenAIError

import app as app_module
import llm
from identity import DEMO_HEADER
from retrievers import get_retriever
from test_answers import FakeModel

QUESTION = "What did the submitter object to in the letter about bid documents?"


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    path = tmp_path / "nested" / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(path))
    return path


@pytest.fixture
def api(index_dir, monkeypatch, log_file):
    retriever = get_retriever("keyword", index_dir)
    monkeypatch.setattr(app_module, "current_retriever", lambda: retriever)
    return TestClient(app_module.app)


def ask(api, question, user=None):
    headers = {DEMO_HEADER: user} if user else {}
    return api.post("/ask", json={"question": question}, headers=headers)


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_every_question_writes_one_line(api, log_file):
    body = ask(api, QUESTION, "analyst.demo").json()
    ask(api, "volcano pizza")
    first, second = lines(log_file)
    assert first == {
        "time": first["time"],
        "request_id": body["request_id"],
        "caller": "analyst.demo",
        "identity_source": "demo-header-unverified",
        "groups": ["foia-office", "public", "staff"],
        "retriever": "keyword",
        "mode": "search_only",
        "passage_ids": [c["passage_id"] for c in body["citations"]],
        "flagged_passage_ids": ["example-agency-incoming-letter.md#2"],
        "model_passage_ids": [],
        "question_chars": len(QUESTION),
    }
    written = datetime.fromisoformat(first["time"])
    assert written.utcoffset() == timedelta(0)
    assert abs(datetime.now(timezone.utc) - written) < timedelta(minutes=1)
    assert (second["caller"], second["mode"], second["passage_ids"]) == (
        "anonymous",
        "no_match",
        [],
    )


def test_question_text_and_passage_text_stay_out_by_default(api, log_file):
    ask(api, QUESTION, "analyst.demo")
    raw = log_file.read_text(encoding="utf-8")
    assert "submitter" not in raw and "Contoso" not in raw


def test_question_text_is_logged_only_when_switched_on(api, log_file, monkeypatch):
    monkeypatch.setenv("AUDIT_LOG_QUESTIONS", "true")
    ask(api, "appeal\nperiod\r\n{}", "staff.demo")
    raw = log_file.read_text(encoding="utf-8")
    assert raw.count("\n") == 1  # a line break in the question stays one record
    assert json.loads(raw)["question"] == "appeal\nperiod\r\n{}"


def test_a_rejected_caller_is_logged(api, log_file):
    assert ask(api, "appeal", "nobody.here").status_code == 401
    (line,) = lines(log_file)
    assert (line["mode"], line["caller"], line["passage_ids"]) == (
        "rejected_identity",
        None,
        [],
    )
    assert "nobody.here" not in log_file.read_text(encoding="utf-8")


def test_the_log_records_what_went_to_the_model(api, log_file, monkeypatch):
    model = FakeModel("Contoso Supply objected [2].")
    monkeypatch.setattr(
        app_module,
        "answer_with_citations",
        lambda q, p: llm.answer_with_citations(q, p, client=model),
    )
    body = ask(api, QUESTION, "analyst.demo").json()
    (line,) = lines(log_file)
    assert body["mode"] == line["mode"] == "model"
    assert line["flagged_passage_ids"] == ["example-agency-incoming-letter.md#2"]
    assert line["model_passage_ids"] == [
        pid for pid in line["passage_ids"] if pid not in line["flagged_passage_ids"]
    ]
    assert line["model_passage_ids"]


def test_a_failed_model_call_is_still_logged(api, log_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")

    def fail(*_):
        raise OpenAIError("secret detail")

    monkeypatch.setattr(app_module, "answer_with_citations", fail)
    assert ask(api, QUESTION, "analyst.demo").status_code == 502
    (line,) = lines(log_file)
    assert line["mode"] == "model_error"
    assert line["passage_ids"] and line["model_passage_ids"]
    assert "example-agency-incoming-letter.md#2" not in line["model_passage_ids"]
    assert "secret" not in log_file.read_text(encoding="utf-8")


def test_no_log_means_no_answer(api, monkeypatch, tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder", encoding="utf-8")
    monkeypatch.setenv("AUDIT_LOG_PATH", str(blocker / "audit.jsonl"))
    searched = []

    class Watching:
        def search(self, *args, **kwargs):
            searched.append(args)
            return []

    monkeypatch.setattr(app_module, "current_retriever", lambda: Watching())
    response = ask(api, "appeal")
    assert response.status_code == 503 and "audit" in response.json()["detail"]
    assert searched == []
