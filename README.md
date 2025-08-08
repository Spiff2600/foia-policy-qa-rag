# FOIA / Policy Q&A — RAG Starter

A minimal Retrieval-Augmented Generation (RAG) starter for **policy/FOIA** Q&A.
Choose **local FAISS** or **Azure AI Search** for retrieval. Designed for GCC/GCC High/DoD IL5/IL6 environments (adjust networking & secrets accordingly).

## Features
- Ingest PDFs/markdown into a local FAISS index (default) or Azure AI Search.
- Simple FastAPI endpoint for `ask(question)` with citations.
- Pluggable prompt + system message for grounded answers.
- Eval + templates for backlog and security review.

## Quickstart
```bash
# 1) Set up environment
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # add your keys/settings

# 2) Ingest sample docs
python ingest.py --data ./data

# 3) Run API
uvicorn app:app --reload --port 8000

# 4) Ask a question
curl -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" -d '{"question":"What is the FOIA response timeline?"}'
```

## Environment (.env)
- `OPENAI_API_KEY` or `AZURE_OPENAI_API_KEY`
- `OPENAI_BASE_URL` (for Azure, e.g., https://<your-endpoint>.openai.azure.com/)
- `OPENAI_MODEL` (e.g., `gpt-4o-mini`)
- `EMBEDDING_MODEL` (e.g., `text-embedding-3-large`)
- `RETRIEVER` (`faiss` or `azure_search`)
- `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_KEY`, `AZURE_SEARCH_INDEX` (if using Azure Search)

## Notes
- Sample data is non-sensitive placeholder text. Replace with sanitized corpora in secure environments.
- For production: private networking, key vault, RBAC/PIM, logging to Sentinel, and an ATO track.
## Deployment (GCC / GCCH / IL5 / IL6)
- **Private networking:** disable public network; use Private Endpoints/VNet.
- **Secrets:** store keys in **Key Vault**; rotate; prefer **Managed Identity**.
- **Identity & RBAC:** **Entra ID + PIM** (JIT, approval, justification).
- **Data protection:** classify inputs/outputs; DLP + content filters; per-tenant isolation.
- **Logging:** app + retrieval logs to **Azure Monitor/Sentinel** (trace prompt/response metadata, tool calls, failures).
- **ATO track:** update SSP (data flows, boundary controls, model usage, IR); attach eval metrics/tests.
