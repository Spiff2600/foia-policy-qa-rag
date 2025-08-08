import os
from typing import List, Dict
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), base_url=os.getenv("OPENAI_BASE_URL") or None)
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

SYSTEM = "You are a policy assistant. Only answer using the provided context. If you don't know, say you don't know. Cite sources by their `source` field."

def format_messages(question: str, passages: List[Dict]) -> list:
    context = ""
    for i, p in enumerate(passages, 1):
        context += f"[{i}] ({p.get('source','doc')})\n{p['text']}\n\n"
    user = f"Question: {question}\n\nContext:\n{context}"
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ]

def answer_with_citations(question: str, passages: List[Dict]) -> Dict:
    messages = format_messages(question, passages)
    res = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.2)
    content = res.choices[0].message.content
    return {"answer": content, "citations": passages}
