# Architecture

One rule runs through the whole design: text reaches a caller, a prompt or a log
only after the access decision has been made for that caller.

```mermaid
flowchart TD
    subgraph ingest ["Ingest (python ingest.py)"]
        docs["data/: .md, .txt, .pdf"] --> ing["ingest.py"]
        labels["data/access.json<br/>file name to groups"] --> ing
        ing -- "no label" --> skipped["skipped, never indexed"]
        ing --> index["index/meta.json<br/>passage_id, text, source,<br/>section, groups"]
    end

    subgraph ask ["Ask (POST /ask)"]
        caller(["caller"]) --> api["app.py"]
        api --> ident["identity.py<br/>resolve_caller: id + groups"]
        api --> search["retrievers.py<br/>search(question, groups, k)"]
        search --> rule["access.py<br/>can_read or Azure filter"]
        index --> search
        search -- "readable passages only" --> guard["guard.py<br/>flag text that reads<br/>like instructions"]
        guard -- "unflagged passages" --> model["llm.py<br/>prompt and model call<br/>(optional)"]
        guard -- "all passages, with flags" --> api
        model --> api
        api --> log["audit.py<br/>one JSON line"]
        api -- "answer, citations, warnings" --> caller
    end
```

## Ingest

1. `ingest.py` reads `access.json` from the data folder. It maps each file name
   to the groups that may read the file. The labels sit beside the documents,
   not inside them, so a document's text cannot set its own label.
2. A file with no entry is skipped without being opened. A label that is empty,
   or is not a list of valid group names, stops the build.
3. Each labeled file is split into passages at its headings. Every passage gets
   the document's label and an id of the form `file-name#n`. The number restarts
   in each document.
4. The passages go to `index/meta.json`. With `--backend faiss` the embeddings go
   to `index/faiss.index`.

## Ask

1. `app.py` first checks that the audit log can be written. If it cannot, the
   request ends with 503 and nothing is searched.
2. `identity.resolve_caller` turns the request into a caller: an id and a set of
   groups. In this repo that function is a stand-in that trusts a header. It is
   the one place a real sign-in plugs in.
3. `search(question, groups, k)` runs on the configured backend. `groups` has no
   default, so no code path can search without naming a caller.
   - **keyword**: picks the passages the caller may read, counts the BM25
     statistics over those passages only, then ranks them.
   - **faiss**: builds an id selector from the readable passages and searches
     the vector index with it. A hidden passage is never a candidate.
   - **azure_search**: sends the query with a `search.in` filter on the groups
     field. The service applies it. The service score is not passed on.
4. The result holds `passage_id`, `text`, `source`, `section` and `score`. The
   label is not in it.
5. `guard.injection_flags` checks each returned passage against a short pattern
   list.
6. If a model is configured, `llm.py` builds the prompt from the unflagged
   passages. Each passage sits between two marker lines that carry a random
   code, new for each request. With no model, or with nothing unflagged, the
   answer is the passage list.
7. `audit.write` appends one line: who asked, their groups, which passages came
   back, which were flagged, which went to the model, and how the request ended.
   Requests that fail are logged too: an unknown caller, a missing index, a
   failed model call.
8. The caller gets the answer, the passages with their flags, any warnings, and
   the request id that is in the log.

## Where each rule lives

| Rule | File | Function |
|---|---|---|
| May this caller read this passage? | `access.py` | `can_read` |
| The same rule as an Azure filter | `access.py` | `azure_security_filter` |
| Who is the caller? | `identity.py` | `resolve_caller` |
| Which documents are indexed at all? | `ingest.py` | `load_labels`, `load_passages` |
| Does this text read like instructions? | `guard.py` | `injection_flags` |
| What does the model see? | `llm.py` | `format_messages` |
| What is recorded? | `audit.py` | `new_record`, `write` |
