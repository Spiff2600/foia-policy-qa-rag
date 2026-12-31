"""The audit log: one JSON line for every question the API receives.

A line says who asked, when, which passages they were given, which of those
went to a model, and how the request ended. It does not hold passage text. It
holds the question text only when ``AUDIT_LOG_QUESTIONS`` is switched on. The
reasons and the costs are in docs/decisions.md.

``AUDIT_LOG_PATH`` sets the file. The default is ``logs/audit.jsonl``.

This file is a plain local file. It is not tamper-evident and nothing rotates
it. Shipping it to a store the application cannot rewrite is left to the
adopter (docs/threat-model.md).
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / "logs" / "audit.jsonl"
_lock = threading.Lock()


def log_path() -> Path:
    return Path(os.getenv("AUDIT_LOG_PATH") or DEFAULT_PATH)


def logs_question_text() -> bool:
    return (os.getenv("AUDIT_LOG_QUESTIONS") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def ensure_writable() -> None:
    """Raise OSError now if the log cannot be appended to.

    The API calls this before it searches, so a question is never answered when
    the answer could not be recorded.
    """
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8"):
        pass


def new_record(question: str) -> dict:
    """A record with every field present. The API fills it in as it goes."""
    record: dict = {
        "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "request_id": uuid.uuid4().hex,
        "caller": None,
        "identity_source": None,
        "groups": [],
        "retriever": (os.getenv("RETRIEVER") or "keyword").strip().lower(),
        "mode": None,
        "passage_ids": [],
        "flagged_passage_ids": [],
        "model_passage_ids": [],
        "question_chars": len(question),
    }
    if logs_question_text():
        record["question"] = question
    return record


def write(record: dict) -> None:
    """Append one record as one line. ``json.dumps`` escapes any line break."""
    line = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    with _lock, log_path().open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
