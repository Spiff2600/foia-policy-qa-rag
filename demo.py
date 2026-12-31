"""Show the access rules working, offline, in one command.

python demo.py

It builds the keyword index from ``data/``, sends three questions through the
same code path as ``POST /ask``, and prints the audit lines they wrote. It never
calls a model, even if a key is configured.
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent

SETTLE = "Who can approve a settlement of a records lawsuit?"
LETTER = "What did the submitter object to in the letter about bid documents?"
STEPS = [
    ("Question 1", SETTLE, "counsel.demo"),
    (None, SETTLE, "analyst.demo"),
    (None, SETTLE, "anonymous"),
    ("Question 2", LETTER, "analyst.demo"),
    ("Question 3", "How long do I have to appeal a denial?", "nobody.here"),
]


def main(index_dir: Path | None = None, log_path: Path | None = None) -> None:
    for name in ("OPENAI_API_KEY", "AZURE_OPENAI_API_KEY"):
        os.environ.pop(name, None)  # the demo stays offline
    import app
    from identity import DEMO_HEADER, IdentityError, demo_caller
    from ingest import build_index
    from retrievers import get_retriever

    for name in ("OPENAI_API_KEY", "AZURE_OPENAI_API_KEY"):
        os.environ.pop(name, None)  # importing app may have read a .env file
    index_dir = index_dir or ROOT / "index"
    log_path = log_path or Path(tempfile.mkdtemp()) / "audit.jsonl"
    os.environ["AUDIT_LOG_PATH"] = str(log_path)

    print("== Build the index")
    build_index(ROOT / "data", index_dir, "keyword")
    retriever = get_retriever("keyword", index_dir)
    app.current_retriever = lambda: retriever

    for title, question, user in STEPS:
        if title:
            print(f"\n== {title}: {question}")
        try:
            who = f"groups: {', '.join(sorted(demo_caller(user).groups))}"
        except IdentityError:
            who = "not in the demo directory"
        print(f"\nAs {user} ({who})")
        headers = {} if user == "anonymous" else {DEMO_HEADER: user}
        request = SimpleNamespace(headers=headers)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                body = app.ask(app.AskReq(question=question), request)
        except HTTPException as exc:
            print(f"  HTTP {exc.status_code}: {exc.detail}")
            continue
        print(f"  mode: {body['mode']}")
        for c in body["citations"]:
            flag = f"  FLAGGED ({', '.join(c['flags'])})" if c["flags"] else ""
            print(f"  [{c['id']}] {c['passage_id']}  {c['section']}{flag}")
        for warning in body["warnings"]:
            print(f"  warning: {warning}")

    print("\n== Audit log (one line per question)")
    print(log_path.read_text(encoding="utf-8").rstrip())


if __name__ == "__main__":
    main()
