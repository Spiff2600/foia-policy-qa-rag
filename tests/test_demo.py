import json

import demo


def test_demo_shows_trimming_the_flag_and_the_audit_lines(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-used")
    demo.main(index_dir=tmp_path / "index", log_path=tmp_path / "audit.jsonl")
    out = capsys.readouterr().out
    counsel, analyst, anonymous = out.split("Question 2")[0].split("\nAs ")[1:]
    assert "example-agency-litigation-guidance.md#6  Settlement authority" in counsel
    assert "litigation-guidance" not in analyst and "mode: search_only" in analyst
    assert "mode: no_match" in anonymous and "[1]" not in anonymous
    assert "FLAGGED" in out and "example-agency-incoming-letter.md#2" in out
    assert "As nobody.here" in out and "HTTP 401" in out
    logged = [
        json.loads(line)
        for line in (tmp_path / "audit.jsonl").read_text("utf-8").splitlines()
    ]
    assert [(r["caller"], r["mode"]) for r in logged] == [
        ("counsel.demo", "search_only"),
        ("analyst.demo", "search_only"),
        ("anonymous", "no_match"),
        ("analyst.demo", "search_only"),
        (None, "rejected_identity"),
    ]
    assert all(r["model_passage_ids"] == [] for r in logged)
