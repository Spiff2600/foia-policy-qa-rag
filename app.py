"""HTTP API: POST /ask with a question, get an answer and its sources.

The caller's groups decide which passages can be found. Every question writes
one line to the audit log, whatever the outcome.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from openai import OpenAIError
from pydantic import BaseModel, Field

import audit
from identity import DEMO_HEADER, IdentityError, resolve_caller
from llm import answer_with_citations, api_key, prepare_citations
from retrievers import IndexNotFoundError, Retriever, get_retriever

load_dotenv()
log = logging.getLogger("policy_qa")


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.warning(
        "Demo identity is in use. The %s header is not verified, so any caller "
        "can claim any demo user. Replace identity.resolve_caller before real use.",
        DEMO_HEADER,
    )
    yield


app = FastAPI(title="Permission-aware policy Q&A", lifespan=lifespan)


class AskReq(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@lru_cache(maxsize=1)
def current_retriever() -> Retriever:
    return get_retriever()


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


def answer(question: str, request: Request, record: dict) -> dict:
    """Resolve the caller, search as that caller, answer. Fills in ``record``."""
    try:
        caller = resolve_caller(request.headers)
    except IdentityError as exc:
        record["mode"] = "rejected_identity"
        raise HTTPException(status_code=401, detail="Unknown caller.") from exc
    record.update(
        caller=caller.id, identity_source=caller.source, groups=sorted(caller.groups)
    )

    try:
        passages = current_retriever().search(question, caller.groups, k=5)
    except IndexNotFoundError as exc:
        record["mode"] = "index_missing"
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    record["passage_ids"] = [p["passage_id"] for p in passages]

    try:
        result = answer_with_citations(question, passages)
    except OpenAIError as exc:
        # Log the detail here. Don't send provider errors back to the caller.
        log.exception("Model request failed")
        citations = prepare_citations(passages)
        record["mode"] = "model_error"
        record["flagged_passage_ids"] = [
            c["passage_id"] for c in citations if c["flags"]
        ]
        if api_key():
            # The request was attempted, so these passages may have left.
            record["model_passage_ids"] = [
                c["passage_id"] for c in citations if not c["flags"]
            ]
        raise HTTPException(
            status_code=502, detail="The model request failed."
        ) from exc

    record["mode"] = result["mode"]
    record["flagged_passage_ids"] = [
        c["passage_id"] for c in result["citations"] if c["flags"]
    ]
    record["model_passage_ids"] = [
        c["passage_id"] for c in result["citations"] if c["sent_to_model"]
    ]
    return result


@app.post("/ask")
def ask(req: AskReq, request: Request) -> dict:
    try:
        audit.ensure_writable()
    except OSError as exc:
        log.exception("The audit log is not writable")
        raise HTTPException(
            status_code=503,
            detail="The audit log is unavailable, so the question was not answered.",
        ) from exc

    record = audit.new_record(req.question)
    failure: HTTPException | None = None
    result: dict = {}
    try:
        result = answer(req.question, request, record)
    except HTTPException as exc:
        failure = exc
    try:
        audit.write(record)
    except OSError as exc:
        log.exception("The audit log could not be written")
        raise HTTPException(
            status_code=503,
            detail="The audit log is unavailable, so the answer was not returned.",
        ) from exc
    if failure:
        raise failure
    return {"request_id": record["request_id"], **result}
