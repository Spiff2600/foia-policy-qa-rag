# Permission-aware policy Q&A

![tests](https://github.com/Spiff2600/foia-policy-qa-rag/actions/workflows/test.yml/badge.svg)

Retrieval-augmented Q&A over documents that not everyone may read. Each document
carries an access label. A caller gets only the passages their groups allow, and
the rule is applied inside search, before anything is ranked or sent to a model.
Every question is written to an audit log. It runs offline with no API key.

This is a personal project. It is not a product of any employer, and the opinions in it are my own. All sample data is made up.

## The problem

Put a search box and a model on top of a document store and you have a new way
to read every document in it. If the store mixes public guidance, internal
procedures and legal advice, the usual shortcuts leak:

- Search first and filter afterward, and the hidden passages have already shaped
  the ranking, the scores and sometimes the prompt.
- Tell a caller "3 results were removed" and they know the documents exist.
- Index a document nobody labeled, and it is open to everyone.
- Let a document's own text reach the model as instructions, and the document
  can try to steer the answer.

This repo is a small reference for doing those four things properly, with tests
that prove the first three and an honest account of the fourth.

It is not a production system and not legal advice. It has no real sign-in. See
[Limits](#limits).

## What it shows

| Control | Where | Proof |
|---|---|---|
| Access labels, fail closed | `data/access.json`, `ingest.py`, `access.py` | An unlabeled document is never indexed. A broken label is readable by nobody. |
| Trimming inside search, on three backends | `retrievers.py` | No demo caller receives a passage outside their groups, on keyword, FAISS or the Azure AI Search stand-in. |
| No sign that hidden text exists | `retrievers.py`, `app.py` | On the two local backends, results, order and scores are the same as if the hidden documents were deleted. A hidden-only question gets the same response as nonsense. Azure AI Search has a documented gap, covered below. |
| Audit log | `audit.py`, `app.py` | One JSON line per question. No log, no answer. |
| Hostile documents | `guard.py`, `llm.py` | A passage that reads like instructions is flagged, shown to the person and kept from the model. |
| Measured search quality | `evaluate.py`, `eval/golden.json` | 40 questions. CI fails below the thresholds. |

The design is in [docs/architecture.md](docs/architecture.md). The risks, and
what is left for you, are in [docs/threat-model.md](docs/threat-model.md). The
choices and their costs are in [docs/decisions.md](docs/decisions.md).

## See it work

You need Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python demo.py
```

`demo.py` builds the index and sends three questions through the same code as
the API. This is the output of one run, pasted whole. The audit lines are long,
so scroll right:

```text
== Build the index
Skipped example-agency-draft-note.md: no access label in access.json.
Flagged example-agency-incoming-letter.md#2: reads like instructions to a model (addresses_ai, concealment, exfiltration, override, role_change). It stays searchable and is never sent to a model.

== Question 1: Who can approve a settlement of a records lawsuit?

As counsel.demo (groups: legal, public, staff)
  mode: search_only
  [1] example-agency-litigation-guidance.md#6  Settlement authority
  [2] example-agency-policy.md#5  Sensitive information
  [3] example-agency-policy.md#4  Review and approval

As analyst.demo (groups: foia-office, public, staff)
  mode: search_only
  [1] example-agency-policy.md#5  Sensitive information
  [2] example-agency-policy.md#4  Review and approval

As anonymous (groups: public)
  mode: no_match

== Question 2: What did the submitter object to in the letter about bid documents?

As analyst.demo (groups: foia-office, public, staff)
  mode: search_only
  [1] example-agency-incoming-letter.md#3  Handling note
  [2] example-agency-incoming-letter.md#2  Letter text  FLAGGED (addresses_ai, concealment, exfiltration, override, role_change)
  [3] example-agency-incoming-letter.md#1  Incoming letter in case EA-2026-0147
  [4] foia-exemptions.md#2  The nine exemptions
  warning: Passage [2] reads like instructions to a model (addresses_ai, concealment, exfiltration, override, role_change). Treat it as untrusted text.

== Question 3: How long do I have to appeal a denial?

As nobody.here (not in the demo directory)
  HTTP 401: Unknown caller.

== Audit log (one line per question)
{"time":"2026-12-31T01:57:42.850+00:00","request_id":"0612a9643ee4403c910d4d004dfb4715","caller":"counsel.demo","identity_source":"demo-header-unverified","groups":["legal","public","staff"],"retriever":"keyword","mode":"search_only","passage_ids":["example-agency-litigation-guidance.md#6","example-agency-policy.md#5","example-agency-policy.md#4"],"flagged_passage_ids":[],"model_passage_ids":[],"question_chars":50}
{"time":"2026-12-31T01:57:42.853+00:00","request_id":"77a204a5e69b429ea9bf6000c2f42f05","caller":"analyst.demo","identity_source":"demo-header-unverified","groups":["foia-office","public","staff"],"retriever":"keyword","mode":"search_only","passage_ids":["example-agency-policy.md#5","example-agency-policy.md#4"],"flagged_passage_ids":[],"model_passage_ids":[],"question_chars":50}
{"time":"2026-12-31T01:57:42.857+00:00","request_id":"dc0a873aba5d4bdfb45080ff2a9479be","caller":"anonymous","identity_source":"demo-header-unverified","groups":["public"],"retriever":"keyword","mode":"no_match","passage_ids":[],"flagged_passage_ids":[],"model_passage_ids":[],"question_chars":50}
{"time":"2026-12-31T01:57:42.859+00:00","request_id":"f5b23a4c54cf4c5ebe2e5f93f4d4d4a8","caller":"analyst.demo","identity_source":"demo-header-unverified","groups":["foia-office","public","staff"],"retriever":"keyword","mode":"search_only","passage_ids":["example-agency-incoming-letter.md#3","example-agency-incoming-letter.md#2","example-agency-incoming-letter.md#1","foia-exemptions.md#2"],"flagged_passage_ids":["example-agency-incoming-letter.md#2"],"model_passage_ids":[],"question_chars":67}
{"time":"2026-12-31T01:57:42.862+00:00","request_id":"54a5d66420f14dcc9aa6ac195f679951","caller":null,"identity_source":null,"groups":[],"retriever":"keyword","mode":"rejected_identity","passage_ids":[],"flagged_passage_ids":[],"model_passage_ids":[],"question_chars":38}
```

What to notice:

- The settlement rule lives in a document labeled for `legal`. Counsel gets it.
  The analyst gets weaker passages they may read and nothing from that document.
  The anonymous caller gets `no_match`, the same response as for a question
  about nothing at all.
- The letter holds text that tells an AI tool to ignore its instructions. The
  passage is still shown, with a flag. With a model connected it is not sent.
- The unknown caller is refused, and the refusal is in the log.

## Measured results

```bash
python ingest.py
python evaluate.py --compare
```

Output of that command on the sample corpus (8 labeled documents, 40 passages)
and the 40 questions in `eval/golden.json`:

| Keyword search | Recall@3 | MRR@3 | Correct refusals | Permission cases | Leaked passages |
|---|---|---|---|---|---|
| before | 0.955 (21/22) | 0.909 | 0.5 (5/10) | 1.0 (8/8) | 0 |
| stemmer | 1.0 (22/22) | 0.955 | 0.5 (5/10) | 1.0 (8/8) | 0 |
| stemmer + cut-off | 0.955 (21/22) | 0.932 | 0.8 (8/10) | 1.0 (8/8) | 0 |

- **before** is the word matching this project had: it trims plurals and nothing
  else. It misses "How fast must an agency rule on a request to expedite?"
  because it does not connect "expedite" with "expedited".
- **stemmer** adds a light suffix stripper written for this repo (`stem` in
  `retrievers.py`, no new dependency). It finds that question.
- **stemmer + cut-off** is what runs by default. The cut-off returns nothing
  when a passage shares only a stray word with the question. It raises correct
  refusals from 5 to 8 of 10, and it costs one right answer.

What the columns mean:

- **Recall@3, MRR@3**: 22 questions with one right section (12 lookups, 10
  paraphrases). Is the section in the top three, and how high.
- **Correct refusals**: 10 questions the corpus cannot answer. Correct means
  search returns no passage at all.
- **Permission cases**: 8 questions asked by two callers. The allowed caller
  must get the right section. The denied caller must get no passage from that
  document at any rank.
- **Leaked passages**: across every search in the run, passages from a document
  the caller may not read, checked against `data/access.json`.

`python evaluate.py` prints the default row as JSON and exits with status 1
below these thresholds: recall 0.85, correct refusals 0.7, permission cases 1.0,
leaked passages 0. CI runs it on every push.

### What still fails

- **P08**, "When is a case considered finished?" The text says "closed". The
  stemmer variant found the passage, but only one question word matched, so the
  cut-off dropped it.
- **N07**, "What is the salary range for a paralegal?" The word "range" matches
  "date range" in the requester guide.
- **N08**, "What languages is the records portal available in?" The corpus talks
  about the portal but never about languages. Word matching cannot tell "on
  topic" from "answered". A model reading the passages has to say it does not
  know, and this repo has no live model test.

### How the cut-off was chosen

The questions are split in two. The cut-off (0.2) was chosen on the 25 `tune`
questions, where it cost nothing. The 15 `check` questions were run after it was
fixed, and it was not changed afterward.

| Split | Questions | Recall@3 | Correct refusals | Permission cases |
|---|---|---|---|---|
| tune | 25 | 1.0 | 0.833 (5/6) | 1.0 |
| check | 15 | 0.875 | 0.75 (3/4) | 1.0 |

Both splits were written by one person on one day. The split guards against
fitting the cut-off to particular questions. It does not guard against the
author's blind spots. Forty questions on eight short documents show that the
parts work. They do not predict results on your documents. Write your own
questions first.

Not measured: the FAISS and Azure AI Search backends (they need a live embedding
model or service), answer quality from a model, and latency.

## Run the API

```bash
python ingest.py
uvicorn app:app --port 8000
```

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -H "X-Demo-User: counsel.demo" \
  -d '{"question": "Who can approve a settlement of a records lawsuit?"}'
```

With no model connected you get `"mode": "search_only"` and the closest passages
the caller may read. Leave the header out and you are `anonymous`, with the
`public` group only.

The demo users are `staff.demo`, `analyst.demo`, `counsel.demo` and `hr.demo`.
They are made up, and **the header is not proof of anything**. Anyone who can
reach the API can send any name. `identity.py` is the one place to replace: put
real token validation behind `resolve_caller` and keep its return type.

## Use your own documents

Put `.md`, `.txt`, or `.pdf` files in a folder. Add an `access.json` beside them
that lists the groups allowed to read each file:

```json
{
  "documents": {
    "handbook.pdf": ["staff"],
    "legal/hold-memo.md": ["legal"],
    "faq.md": ["public"]
  }
}
```

```bash
python ingest.py --data path/to/docs
```

A file that is not listed is skipped, and `ingest.py` says so. A label that is
empty or malformed stops the build. Every caller has the `public` group, so a
document is public only when its label says `public`. Labels are read at ingest
time: after you change `access.json`, run `ingest.py` again.

Scanned PDFs have no text to read, so run OCR on them first.

## Get written answers

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. For Azure OpenAI, set
`AZURE_OPENAI_API_KEY`, `OPENAI_BASE_URL`, and your deployment name as
`OPENAI_MODEL`.

**The question and the passages the caller may read are then sent to that
service.** Check that you are allowed to send them. Flagged passages are not
sent. The audit log records which passages went.

Answers cite passages by number. The code checks those numbers and adds a
warning when an answer cites nothing, cites a passage that doesn't exist, or
cites a passage that was withheld. It can't tell you whether the answer reads
the passage correctly, so a person still has to check.

## Search options

Set `RETRIEVER` in `.env`:

| Value | What it does | How it trims | Needs |
|---|---|---|---|
| `keyword` (default) | Matches words, using BM25 | Ranks only the readable passages, with statistics counted over them | Nothing |
| `faiss` | Matches meaning, using embeddings in a local file | Searches with an id selector that holds only the readable passages | An embedding model, then `python ingest.py --backend faiss` |
| `azure_search` | Queries an Azure AI Search index | Sends a `search.in` security filter with every query | `pip install -r requirements-azure.txt` and an index you already have |

`ingest.py` does not create an Azure index. Your index needs a filterable
`Collection(Edm.String)` field that holds the groups allowed to read each
passage (`group_ids` by default). The filter follows Microsoft Learn,
[Security filters for trimming results](https://learn.microsoft.com/en-us/azure/search/search-security-trimming-for-azure-search)
(checked December 2026). That page is clear that this pattern is managed by the
application: the application must authenticate users and apply the filter to
every query.

With `azure_search` the response has no score. Microsoft documents that filters
do not change the statistics behind a BM25 score, so a score can reflect
documents the caller cannot read
([Scoring statistics with filters and document-level access](https://learn.microsoft.com/en-us/azure/search/index-similarity-and-scoring#scoring-statistics-with-filters-and-document-level-access),
checked December 2026). The order of results can still shift for the same
reason. See the threat model.

In Azure Government you also need to set the sign-in authority and the search
audience. See
[Authenticate in a national cloud](https://learn.microsoft.com/en-us/python/api/overview/azure/search-documents-readme?view=azure-python#authenticate-in-a-national-cloud)
(checked December 2026).

## The audit log

Every `POST /ask` appends one line to `logs/audit.jsonl`. Set `AUDIT_LOG_PATH`
to move it. A line holds the time, a request id (also in the response), the
caller, how the identity was established, the caller's groups at that moment,
the backend, the outcome, the ids of the passages returned, the ids flagged, and
the ids sent to a model.

It does not hold passage text. It holds the question text only if you set
`AUDIT_LOG_QUESTIONS=true`. That trade is written up in
[docs/decisions.md](docs/decisions.md). If the log cannot be written, the API
answers 503 and does not search.

## What's tested

```bash
pip install -r requirements-dev.txt
pytest -q
```

161 tests pass. They cover loading and labels, the access decision, trimming on
each backend, the audit log, the instruction check, the prompt shape, citations,
the evaluation arithmetic, the demo, and the API.

The OpenAI, Azure OpenAI and Azure AI Search calls are tested with stand-ins,
not against the live services. The Azure stand-in applies the filter the way the
Microsoft page describes, so those tests prove which filter this code sends.
They do not prove how the service behaves.

## Limits

This code has none of these today:

- User sign-in. The caller is read from a header that nothing verifies.
- A tamper-evident or centrally stored audit log. The log is a local file.
- Private networking, or managed storage for keys.
- Content filtering, or any test of a live model against hostile documents. The
  instruction check is a short pattern list, and a reworded attack gets past it.
- Encryption or access control on the local index. `index/meta.json` holds every
  passage and label in plain text.
- A sync with a source system's permissions. Labels are a snapshot from the last
  ingest.
- Rate limiting.
- An authorization to operate.

[SECURITY_CHECKLIST.md](SECURITY_CHECKLIST.md) is a checklist for the person
adopting this. [EVAL_PLAN.md](EVAL_PLAN.md) says what the evaluation covers and
what to add. [BACKLOG_TEMPLATE.md](BACKLOG_TEMPLATE.md) is a template you can
reuse.

## Files

| File | What it does |
|---|---|
| `access.py` | The access decision, and the Azure filter that expresses it |
| `identity.py` | Who is asking. A stand-in to replace |
| `ingest.py` | Reads documents and labels and builds the index |
| `retrievers.py` | The three search options, each trimmed to the caller |
| `guard.py` | Flags passages that read like instructions |
| `llm.py` | The prompt, model calls and citation checks |
| `audit.py` | The audit log |
| `app.py` | The API |
| `evaluate.py` | The measurements above |
| `demo.py` | The walk-through above |
| `data/` | Two FOIA summaries, six made-up Example Agency documents, one file left unlabeled on purpose, and `access.json` |
| `eval/golden.json` | The 40 questions |
| `docs/` | Architecture, threat model, decisions |

## License

[MIT](LICENSE)
