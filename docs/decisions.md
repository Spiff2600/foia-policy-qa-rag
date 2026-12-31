# Decisions

Short records of the choices that shape this repo. Each one says what was
decided, what else was on the table, why, and what it costs.

## 1. Labels live in a file beside the documents

- **Decision:** `access.json` in the data folder maps each file to its groups.
- **Options:** a header inside each document, a folder per audience, or a
  separate file.
- **Why:** a label inside a document is written by whoever wrote the document.
  A separate file has one owner and works the same for PDF, text and markdown.
- **Cost:** the file and the folder can drift apart. Ingest reports files with
  no entry, but it cannot know a label is wrong.

## 2. No label means not indexed

- **Decision:** ingest skips a file with no label and stops on a broken one.
  Search also treats a passage with a missing or malformed label as unreadable.
- **Options:** treat unlabeled files as public, give them a default group, or
  refuse them.
- **Why:** the safe failure for a forgotten label is silence, not exposure. The
  second check in search covers an index that was edited or built by other code.
- **Cost:** pointing ingest at a new folder does nothing until someone writes
  `access.json`. That is one more step than before.

## 3. Trim before ranking, and count statistics per caller

- **Decision:** keyword search selects the readable passages first and computes
  BM25 statistics over them alone.
- **Options:** rank everything and drop hidden results; filter first but keep
  corpus-wide statistics; filter first with statistics per caller.
- **Why:** dropping after ranking can return fewer than k results and shows
  gaps. Corpus-wide statistics let the score of a visible passage move when a
  hidden document changes. With statistics per caller, the output equals that of
  an index with the hidden documents deleted, and a test checks exactly that.
- **Cost:** the same passage scores differently for different callers.
  Statistics are computed once per distinct group set and kept for up to 256
  sets. This was not measured on a large corpus.

## 4. Azure AI Search: security filter, and no score in the response

- **Decision:** send a `search.in` filter on a groups field with every query,
  ask only for the id, text and source fields, and return `score: null`.
- **Options:** the service's built-in document-level access control, a security
  filter, or one index per audience.
- **Why:** the filter needs only one filterable field, matches how the local
  backends work, and can be tested with a stand-in. The score is dropped because
  Microsoft documents that filters do not change the statistics behind it.
- **Cost:** the application carries the whole burden: one query without the
  filter is a leak. Rank order can still reflect hidden documents. Callers lose
  a number that the other backends return. Use one index per audience if that
  matters.

## 5. Identity sits behind one function, and the demo version is fake

- **Decision:** `identity.resolve_caller` is the only code that decides who is
  asking. Here it trusts a header and looks the name up in a made-up directory.
- **Options:** ship no identity at all, pull in a token library and a sample
  tenant, or ship a marked stand-in behind a seam.
- **Why:** trimming and audit need a caller to be tested. Real validation
  depends on an identity provider this repo does not have, and a half-working
  sample would look safer than it is.
- **Cost:** the repo cannot be exposed as it stands. The file, the startup
  warning and each audit line say so.

## 6. Every caller has the `public` group

- **Decision:** the identity seam adds `public` to every caller, including one
  with no header. A document is public only if its label says `public`.
- **Options:** refuse anonymous callers, or special-case public documents in
  the access rule.
- **Why:** it keeps the access rule to one line with no exceptions.
- **Cost:** a typo that labels a restricted file `public` opens it to everyone.
  Review `access.json` like code.

## 7. The audit log leaves the question text out by default

- **Decision:** a line records the caller, groups, passage ids, outcome and the
  question's length. `AUDIT_LOG_QUESTIONS=true` adds the text.
- **Options:** always log the text, log a hash, never log it, or make it a
  switch.
- **Why:** the log's first purpose is to answer "who was given which passages, and
  when". Ids answer that. Question text is free text from people. It can hold
  names and case details, and it would make the log as sensitive as the
  documents, with a longer life. A hash of a short question can be guessed, so
  it gives little.
- **Cost:** with the default you cannot read what someone asked, so you cannot
  spot a person probing for a topic from the questions alone. You see only the
  pattern of what they were given. Switch it on if your investigations need it,
  and then protect and expire the log like the documents.

## 8. No log, no answer

- **Decision:** the API checks the log before it searches and answers 503 if it
  cannot write.
- **Options:** answer anyway and log the failure elsewhere, or refuse.
- **Why:** an answer with no record is the case an audit exists to prevent.
- **Cost:** a full disk takes the service down. One gap remains: if the write
  fails after a model call, the passages have already been sent.

## 9. Flagged passages are shown to people and kept from the model

- **Decision:** a passage that matches the instruction patterns stays in the
  results with its flag, and is left out of the prompt.
- **Options:** drop it silently, send it with a warning, or withhold it from
  the model only.
- **Why:** the person may need that record, and hiding it would be a way to
  suppress evidence. The model is the party that can be steered, so it is the
  one that does not get the text.
- **Cost:** a harmless passage that happens to match is missing from written
  answers. A hostile passage that avoids the patterns goes through. The check
  lowers the easy risk and does not remove the hard one.

## 10. Passage markers carry a random code

- **Decision:** each passage in the prompt sits between marker lines with a code
  drawn for that request.
- **Options:** plain numbering as before, fixed tags with escaping, or a random
  code.
- **Why:** a document cannot contain a code chosen after it was written, so it
  cannot close its own passage and pose as the next instruction. Escaping has to
  get every case right. The code does not.
- **Cost:** two extra lines per passage in the prompt. It is a formatting
  defense. Whether a given model honors it was not tested.

## 11. The no-answer cut-off uses weighted coverage

- **Decision:** keyword search returns a passage only if the question words it
  holds carry at least 0.2 of the question's total weight. Rare words weigh
  more. Words found nowhere weigh the most.
- **Options:** no cut-off, a minimum BM25 score, or a coverage share.
- **Why:** a BM25 score has no fixed scale, so one threshold does not travel
  between corpora or callers. A share is between 0 and 1 and reads plainly.
- **Cost:** measured on the golden set, it lost one right answer (P08) and
  still lets two wrong ones through. The value 0.2 was picked on 25 questions.
  Check it against your own before you rely on it.

## 12. A short stemmer written here

- **Decision:** strip plurals, -ed, -ing, -ion after s or t, final e and y.
- **Options:** keep exact matching, add a stemming library, or use embeddings.
- **Why:** the measured miss was one word form. A dependency or a model call is
  a large answer to that, and the default path has to run offline.
- **Cost:** it misses irregular forms and related nouns, and tests record two
  such misses. It can merge unrelated words that share a stem.

## 13. Passage ids count within a document

- **Decision:** ids look like `file-name#3`.
- **Options:** one running number for the corpus, a random id, or a number per
  document.
- **Why:** a running number shows a caller the size of what they cannot see: ids
  7 and 19 with nothing between. A per-document number shows nothing, because a
  document is readable as a whole or not at all.
- **Cost:** the file name is part of the id, so it appears in the audit log.
