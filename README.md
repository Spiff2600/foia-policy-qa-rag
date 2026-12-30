# FOIA and policy Q&A starter

A small retrieval-augmented generation (RAG) example. You give it policy
documents, ask a question, and get back the passages that answer it, with a
written answer if you connect a model.

It runs offline with no API key, so you can try it before you decide whether to
connect anything.

This is a learning project. It is not a production system and not legal advice.

## Try it

You need Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python ingest.py                 # reads the sample documents in data/
uvicorn app:app --port 8000
```

Open http://127.0.0.1:8000/docs and try `POST /ask`, or use curl:

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How long do I have to appeal a denial?"}'
```

With no model connected you get `"mode": "search_only"` and the closest
passages.

## Use your own documents

Put `.md`, `.txt`, or `.pdf` files in a folder and point the loader at it:

```bash
python ingest.py --data path/to/docs
```

Scanned PDFs have no text to read, so run OCR on them first.

## Get written answers

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. For Azure OpenAI, set
`AZURE_OPENAI_API_KEY`, `OPENAI_BASE_URL`, and your deployment name as
`OPENAI_MODEL`.

**Your question and the matching passages are then sent to that service.** Check
that you are allowed to send them.

Answers cite passages by number. The code checks those numbers and adds a
warning when an answer cites nothing or cites a passage that doesn't exist. It
can't tell you whether the answer reads the passage correctly, so a person still
has to check.

## Search options

Set `RETRIEVER` in `.env`:

| Value | What it does | Needs |
|---|---|---|
| `keyword` (default) | Matches words, using BM25 | Nothing |
| `faiss` | Matches meaning, using embeddings in a local file | An embedding model, then `python ingest.py --backend faiss` |
| `azure_search` | Queries an Azure AI Search index | `pip install -r requirements-azure.txt` and an index you already have |

`ingest.py` does not create an Azure index. In Azure Government you also need to
set the sign-in authority and the search audience. See
[Authenticate in a national cloud](https://learn.microsoft.com/en-us/python/api/overview/azure/search-documents-readme?view=azure-python#authenticate-in-a-national-cloud).

## Check the search quality

```bash
python evaluate.py
```

This asks the 10 questions in `eval/golden.json` and checks whether the right
section is in the top three. Keyword search finds 9 of 10 on the sample
documents. It misses "How fast must an agency rule on a request to expedite?"
because it doesn't connect "expedite" with "expedited". Ten questions on three
short documents is a smoke test, not a benchmark. Write your own questions
before you trust it with your documents.

## What's tested

`pytest` covers loading, search, citations, and the API. The OpenAI, Azure
OpenAI, and Azure AI Search calls are tested with stand-ins, not against the
live services.

## Before you use this with real agency data

This code has none of these today:

- User sign-in, or any limit on which documents a person can search
- Audit logging of who asked what
- Private networking, or managed storage for keys
- Content filtering, or testing against hostile documents
- An authorization to operate

[SECURITY_CHECKLIST.md](SECURITY_CHECKLIST.md) is a starting list.
[EVAL_PLAN.md](EVAL_PLAN.md) and [BACKLOG_TEMPLATE.md](BACKLOG_TEMPLATE.md) are
templates you can reuse.

## Files

| File | What it does |
|---|---|
| `ingest.py` | Reads documents and builds the index |
| `retrievers.py` | The three search options |
| `llm.py` | Model calls and citation checks |
| `app.py` | The API |
| `evaluate.py` | The search check |
| `data/` | Two FOIA summaries and one made-up agency policy |

## License

[MIT](LICENSE)
