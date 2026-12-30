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
]


@pytest.fixture(autouse=True)
def no_real_settings(monkeypatch):
    """Tests never use a key or address from the developer's own machine."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def index_dir(tmp_path):
    from ingest import build_index

    build_index(ROOT / "data", tmp_path, "keyword")
    return tmp_path
