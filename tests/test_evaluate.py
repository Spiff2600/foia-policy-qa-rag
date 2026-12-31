import json

import pytest

import evaluate as evaluate_module
from conftest import LABELS, ROOT
from evaluate import compare, evaluate, failures
from retrievers import get_retriever

GOLDEN = json.loads((ROOT / "eval" / "golden.json").read_text(encoding="utf-8"))

SMALL = [
    {"id": "a", "type": "lookup", "split": "tune", "caller": "anonymous"},
    {"id": "b", "type": "paraphrase", "split": "check", "caller": "anonymous"},
    {"id": "c", "type": "no_answer", "split": "tune", "caller": "anonymous"},
    {"id": "d", "type": "no_answer", "split": "check", "caller": "anonymous"},
    {"id": "e", "type": "permission", "split": "tune"},
]
for item, question in zip(SMALL, ["first", "second", "none", "noise", "secret"]):
    item["question"] = question
for item in (SMALL[0], SMALL[1]):
    item.update(source="foia-time-limits.md", section="Appeals")
SMALL[4].update(
    allowed="counsel.demo",
    denied="anonymous",
    source="example-agency-litigation-guidance.md",
    section="Litigation hold",
)


def passage(source, section):
    return {"passage_id": f"{source}#1", "source": source, "section": section}


class Scripted:
    """A retriever that returns what the test tells it to."""

    def __init__(self, leak=False):
        self.leak = leak

    def search(self, question, groups, k=5):
        appeals = passage("foia-time-limits.md", "Appeals")
        other = passage("foia-exemptions.md", "Foreseeable harm")
        hold = passage("example-agency-litigation-guidance.md", "Litigation hold")
        if question == "first":
            return [appeals]
        if question == "second":
            return [other, appeals][:k]
        if question == "noise":
            return [other]
        if question == "secret" and ("legal" in groups or self.leak):
            return [hold]
        return []


def test_metrics_are_counted_as_documented():
    report = evaluate(Scripted(), SMALL, k=3, labels=LABELS)
    assert report["answerable"] == 2
    assert report["recall_at_k"] == 1.0
    assert report["mrr_at_k"] == 0.75  # ranks 1 and 2
    assert report["correct_refusal_rate"] == 0.5  # "noise" returned a passage
    assert report["permission_pass_rate"] == 1.0
    assert report["leaked_passages"] == 0
    assert report["wrong_refusals"] == ["d"]
    assert report["by_split"]["check"]["correct_refusal_rate"] == 0.0


def test_a_leak_fails_the_permission_case_and_is_counted():
    report = evaluate(Scripted(leak=True), SMALL, k=3, labels=LABELS)
    assert report["permission_pass_rate"] == 0.0
    assert report["leaked_passages"] >= 1
    assert any("leaked_passages" in line for line in failures(report))


def test_rank_beyond_k_is_a_miss():
    report = evaluate(Scripted(), SMALL, k=1, labels=LABELS)
    assert report["recall_at_k"] == 0.5 and report["misses"] == ["b"]


def test_main_exits_non_zero_below_a_threshold(monkeypatch, capsys):
    monkeypatch.setattr(evaluate_module, "get_retriever", lambda: Scripted(leak=True))
    monkeypatch.setattr(evaluate_module, "load_golden", lambda: SMALL)
    monkeypatch.setattr("sys.argv", ["evaluate.py"])
    with pytest.raises(SystemExit) as stopped:
        evaluate_module.main()
    assert stopped.value.code == 1
    assert "FAILED" in capsys.readouterr().out


def test_main_exits_zero_on_the_sample_index(index_dir, monkeypatch, capsys):
    monkeypatch.setattr(
        evaluate_module, "get_retriever", lambda: get_retriever("keyword", index_dir)
    )
    monkeypatch.setattr("sys.argv", ["evaluate.py"])
    evaluate_module.main()
    assert json.loads(capsys.readouterr().out)["questions"] == 40


def test_the_stemmer_fixes_the_expedite_question(index_dir):
    rows = {row["variant"]: row for row in compare(index_dir, GOLDEN, k=3)}
    assert "P01" in rows["before"]["misses"]
    assert "P01" not in rows["stemmer"]["misses"]
    assert "P01" not in rows["stemmer + cut-off"]["misses"]
