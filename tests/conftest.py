import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SETTINGS = [
    "OPENAI_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "EMBEDDING_MODEL",
    "RETRIEVER",
    "AUDIT_LOG_PATH",
    "AUDIT_LOG_QUESTIONS",
    "AZURE_SEARCH_TEXT_FIELD",
    "AZURE_SEARCH_SOURCE_FIELD",
    "AZURE_SEARCH_ID_FIELD",
    "AZURE_SEARCH_GROUPS_FIELD",
]

# The labels as written in the sample manifest. Tests use this as an oracle that
# does not pass through the code under test.
LABELS = json.loads((ROOT / "data" / "access.json").read_text(encoding="utf-8"))[
    "documents"
]

DEMO_CALLERS = ["anonymous", "staff.demo", "analyst.demo", "counsel.demo", "hr.demo"]


def readable_sources(groups) -> set[str]:
    return {source for source, label in LABELS.items() if set(label) & set(groups)}


@pytest.fixture(autouse=True)
def no_real_settings(monkeypatch, tmp_path):
    """Tests never use a key, address or log file from the developer's machine."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit-default.jsonl"))


@pytest.fixture
def index_dir(tmp_path):
    from ingest import build_index

    build_index(ROOT / "data", tmp_path / "index", "keyword")
    return tmp_path / "index"


def fake_embed(texts, model=None):
    """A tiny stand-in for an embedding model: counts of a few words."""
    words = [
        "appeal",
        "weekend",
        "trade",
        "redaction",
        "intake",
        "track",
        "litigation",
        "medical",
        "portal",
        "objection",
    ]
    return [[t.lower().count(w) + 0.01 for w in words] for t in texts]


class FakeSearchClient:
    """Stands in for the Azure AI Search client.

    It holds passages with a ``group_ids`` field and applies the security filter
    the way the Microsoft Learn page describes: a document matches when its
    ``group_ids`` holds one of the listed values. With no filter it returns
    everything, so a retriever that forgets the filter fails the leak tests.
    """

    FILTER = re.compile(r"(\w+)/any\(g:search\.in\(g, '([^']*)', ','\)\)")

    def __init__(self, docs: list[dict]):
        self.docs = [
            {
                "id": d["passage_id"],
                "text": d["text"],
                "source": d["source"],
                "group_ids": d["groups"],
            }
            for d in docs
        ]
        self.calls: list[dict] = []

    def search(self, search_text, top, filter=None, select=None):
        self.calls.append({"filter": filter, "select": select, "top": top})
        docs = self.docs
        if filter is not None:
            match = self.FILTER.fullmatch(filter)
            assert match, f"Unexpected filter: {filter}"
            field, allowed = match.group(1), set(match.group(2).split(","))
            docs = [d for d in docs if set(d.get(field) or []) & allowed]
        words = set(search_text.lower().split())
        ranked = sorted(
            docs, key=lambda d: -len(words & set(d["text"].lower().split()))
        )
        keep = select or ["id", "text", "source", "group_ids"]
        return [
            {**{f: d[f] for f in keep}, "@search.score": 9.9 - n}
            for n, d in enumerate(ranked[:top])
        ]
