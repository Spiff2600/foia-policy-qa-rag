import json

import pytest

from conftest import LABELS, ROOT
from ingest import build_index, chunk_text, split_sections


def write_labels(folder, labels):
    (folder / "access.json").write_text(
        json.dumps({"documents": labels}), encoding="utf-8"
    )


def read_meta(index_dir):
    return json.loads((index_dir / "meta.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("length", [0, 1, 119, 120, 1199, 1200, 1201, 5000])
def test_chunking_finishes_and_keeps_all_text(length):
    text = "".join(chr(97 + i % 26) for i in range(length))
    chunks = chunk_text(text)
    rebuilt = chunks[0] if chunks else ""
    for chunk in chunks[1:]:
        rebuilt += chunk[120:]
    assert rebuilt == text
    assert all(len(c) <= 1200 for c in chunks)


def test_overlap_must_be_smaller_than_chunk():
    with pytest.raises(ValueError):
        chunk_text("abc", chunk_size=10, overlap=10)


def test_sections_follow_headings():
    text = "intro\n# Title\n\n## One\nfirst\n## Two\nsecond\n"
    assert split_sections(text) == [("", "intro"), ("One", "first"), ("Two", "second")]


def test_build_index_reads_the_folder_you_pass(tmp_path):
    data = tmp_path / "docs"
    (data / "sub").mkdir(parents=True)
    (data / "sub" / "note.txt").write_text("Badge policy", encoding="utf-8")
    (data / "image.png").write_bytes(b"not text")
    write_labels(data, {"sub/note.txt": ["staff"]})
    assert build_index(data, tmp_path / "index", "keyword") == 1
    assert read_meta(tmp_path / "index")["docs"][0]["source"] == "sub/note.txt"


def test_empty_folder_is_reported(tmp_path):
    with pytest.raises(SystemExit, match="No .md"):
        build_index(tmp_path, tmp_path / "index", "keyword")


def test_every_passage_carries_its_document_label(index_dir):
    docs = read_meta(index_dir)["docs"]
    assert {d["source"] for d in docs} == set(LABELS)
    for doc in docs:
        assert doc["groups"] == sorted(LABELS[doc["source"]])


def test_passage_ids_count_within_one_document(index_dir):
    # A single running number across the corpus would show gaps to a caller who
    # can only read some documents. Numbering restarts in each document.
    docs = read_meta(index_dir)["docs"]
    for source in LABELS:
        ids = [d["passage_id"] for d in docs if d["source"] == source]
        assert ids == [f"{source}#{n}" for n in range(1, len(ids) + 1)]


def test_unlabeled_document_is_not_indexed(index_dir, capsys):
    build_index(ROOT / "data", index_dir, "keyword")
    assert "example-agency-draft-note.md" in capsys.readouterr().out
    raw = (index_dir / "meta.json").read_text(encoding="utf-8")
    assert "draft-note" not in raw and "preferred" not in raw


def test_folder_without_labels_indexes_nothing(tmp_path):
    data = tmp_path / "docs"
    data.mkdir()
    (data / "note.txt").write_text("Badge policy", encoding="utf-8")
    with pytest.raises(SystemExit, match="access.json"):
        build_index(data, tmp_path / "index", "keyword")
    assert not (tmp_path / "index" / "meta.json").exists()


@pytest.mark.parametrize("label", [[], "staff", ["two words"], None, [""]])
def test_bad_label_stops_the_build(tmp_path, label):
    data = tmp_path / "docs"
    data.mkdir()
    (data / "note.txt").write_text("Badge policy", encoding="utf-8")
    write_labels(data, {"note.txt": label})
    with pytest.raises(SystemExit, match="note.txt"):
        build_index(data, tmp_path / "index", "keyword")


def test_ingest_reports_passages_that_look_like_instructions(index_dir, capsys):
    build_index(ROOT / "data", index_dir, "keyword")
    out = capsys.readouterr().out
    assert "example-agency-incoming-letter.md#2" in out
