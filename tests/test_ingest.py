import json

import pytest

from ingest import build_index, chunk_text, split_sections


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
    assert build_index(data, tmp_path / "index", "keyword") == 1
    meta = json.loads((tmp_path / "index" / "meta.json").read_text(encoding="utf-8"))
    assert meta["docs"][0]["source"] == "sub/note.txt"


def test_empty_folder_is_reported(tmp_path):
    with pytest.raises(SystemExit, match="No .md"):
        build_index(tmp_path, tmp_path / "index", "keyword")
