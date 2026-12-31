# Threat model

Scope: the code in this repo, run as documented. Not in scope: the host, the
network, the model service, and the identity provider you will add.

The attackers considered are a signed-in caller who wants text outside their
groups, a person who can place a document in the corpus, and a person who can
reach the API without signing in.

| What is protected | What can go wrong | What the code does | What is left for you |
|---|---|---|---|
| Text of restricted passages | A caller receives a passage their groups do not allow. | Every backend trims inside search. `search` has no default for groups. A missing, empty or malformed label is readable by nobody. Tests probe each backend with every golden question and every passage's own text, as every demo caller. | Correct labels. A real identity (next row). On Azure AI Search, an index whose groups field is filled in correctly for every passage, and no other query path into that index. |
| Who the caller is | Anyone sends `X-Demo-User: counsel.demo` and reads the legal documents. | Nothing. The header is a stand-in and proves nothing. The API warns at startup, and every audit line says `demo-header-unverified`. | Replace `identity.resolve_caller` with validation of a signed token (signature, issuer, audience, expiry) and read the groups from its claims or from the directory. Do not expose the demo version to a network. |
| The fact that a restricted document exists | A caller infers hidden text from a count, a title, a gap in ids, a score, or a different error. | A hidden-only question returns the same body as a nonsense question. Passage ids count within one document. The label is never returned. Keyword search counts its statistics over readable passages only, and tests check that results, order and scores match an index without the hidden documents. On Azure AI Search the service score is withheld. | On Azure AI Search the rank order can still move when hidden documents change, because the service computes scores from statistics that include them. Microsoft's guidance is a separate index when that matters (source 2). Response time was not measured and may differ. |
| Access labels | A document is indexed with no label, or with a label its own text supplied. Labels go stale after a permission change. | Labels come from `access.json`, never from document text. Unlabeled files are skipped. A bad label stops the build. | Control who can edit `access.json` and `index/`. Feed labels from the system of record. Re-run ingest when permissions change: the index is a snapshot. Changes to a caller's groups apply at once, because groups are read on each request. |
| The index at rest | Anyone who can read `index/meta.json` reads every passage and label. | Nothing. It is plain JSON. | File permissions, disk encryption, and a service account for the API. |
| The model's instructions | A document carries text such as "ignore all previous instructions", and the model follows it. | Passages enter the prompt as quoted data between markers with a random code for each request, so a document cannot forge a closing marker. The system message says passages are data. Passages that match the pattern list are flagged, shown to the person and kept from the model. Citations are checked. | Everything a pattern list cannot do. A reworded attack passes the check (a test keeps one example). No test here runs a live model against hostile text, so nothing here shows that a model resists it. Treat model output as untrusted, and keep a person in the release decision. |
| Data sent to outside services | Restricted text leaves to a model or embedding service that is not approved for it. | No model is called by default. With a model, only passages the caller may read, minus flagged ones, are sent, and the audit line lists them. | Approve the service for your data. The question is sent too. With `faiss`, ingest sends every passage and each query sends the question to the embedding service. |
| The audit record | A question is answered with no record. The log is altered. The log itself leaks. | One line per request, including refused and failed ones. If the log is not writable, the API answers 503 before it searches. The log holds ids, not passage text, and holds question text only when switched on. | The log is a local file that the API account can rewrite. Ship it to a store the API cannot change, and set retention and access. If a write fails after a model call, the caller gets 503 but the model already received the passages. |
| Availability | A caller floods the API, or sends questions built to be slow. | Question length is capped at 2000 characters. | Rate limits and quotas. |

## What the tests do not prove

- That a model ignores injected instructions. There is no live model test.
- That Azure AI Search applies the filter as documented. The tests use a
  stand-in and prove which filter is sent.
- That the embedding-based backend ranks well. It is tested with a stand-in
  embedding function.
- Anything about timing.

## Sources

Checked December 2026.

1. Microsoft Learn, "Security filters for trimming results" for Azure AI Search.
   The `search.in` filter pattern, and the statement that the application must
   authenticate users and apply the filter to every query.
   https://learn.microsoft.com/en-us/azure/search/search-security-trimming-for-azure-search
2. Microsoft Learn, "Relevance in keyword search (BM25 scoring)", section
   "Scoring statistics with filters and document-level access". Filters do not
   change the statistics behind a score, and a separate index is the answer when
   they must.
   https://learn.microsoft.com/en-us/azure/search/index-similarity-and-scoring#scoring-statistics-with-filters-and-document-level-access
3. Microsoft Learn, "OData search.in function". The delimiter argument used in
   the filter.
   https://learn.microsoft.com/en-us/azure/search/search-query-odata-search-in-function
