"""HTTP API: POST /ask with a question, get an answer and its sources."""

from __future__ import annotations

import logging
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from openai import OpenAIError
from pydantic import BaseModel, Field

from llm import answer_with_citations
from retrievers import IndexNotFoundError, Retriever, get_retriever

load_dotenv()
log = logging.getLogger("policy_qa")

app = FastAPI(title="FOIA and policy Q&A starter")


class AskReq(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@lru_cache(maxsize=1)
def current_retriever() -> Retriever:
    return get_retriever()


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.post("/ask")
def ask(req: AskReq) -> dict:
    try:
        passages = current_retriever().search(req.question, k=5)
        return answer_with_citations(req.question, passages)
    except IndexNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OpenAIError as exc:
        # Log the detail here. Don't send provider errors back to the caller.
        log.exception("Model request failed")
        raise HTTPException(
            status_code=502, detail="The model request failed."
        ) from exc
