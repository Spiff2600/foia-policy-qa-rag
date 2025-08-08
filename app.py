import os
from fastapi import FastAPI
from pydantic import BaseModel
from dotenv import load_dotenv
from retrievers import get_retriever
from llm import answer_with_citations

load_dotenv()

app = FastAPI()
retriever = get_retriever()

class AskReq(BaseModel):
    question: str

@app.post("/ask")
def ask(req: AskReq):
    passages = retriever.search(req.question, k=5)
    answer = answer_with_citations(req.question, passages)
    return answer
