# Evaluation plan

What exists today, what it does not cover, and what to add before you trust this
with your own documents.

## What exists

`evaluate.py` runs the 40 questions in `eval/golden.json` against the search
backend you have configured. No model is involved.

| Kind | Count | What passes |
|---|---|---|
| `lookup` | 12 | The right section is in the top k for the named caller. |
| `paraphrase` | 10 | The same, for a question worded differently from the text. |
| `no_answer` | 10 | Search returns nothing. |
| `permission` | 8 | The allowed caller gets the right section. The denied caller gets no passage from that document at any rank. |

It reports recall at k, mean reciprocal rank, the correct-refusal rate, the
permission-case pass rate, and a count of leaked passages checked against
`data/access.json`. It reports each of these again for the `tune` and `check`
splits.

It exits with status 1 below these thresholds, and CI runs it on every push:

| Result | Threshold |
|---|---|
| Recall at 3 | 0.85 |
| Correct-refusal rate | 0.7 |
| Permission-case pass rate | 1.0 |
| Leaked passages | 0 |

`python evaluate.py --compare` shows keyword search before and after the stemmer
and the no-answer cut-off. The measured numbers are in the README.

## What it does not cover

- **Answers.** Nothing scores what a model writes: not correctness, not whether
  a citation supports the claim, not whether it declines when it should.
- **Hostile documents against a live model.** The tests check the prompt shape
  and the flag. They do not check what a model does.
- **The FAISS and Azure AI Search backends.** They need a live embedding model
  or service. The tests use stand-ins.
- **Latency.**
- **Scale.** Eight short documents say little about eight thousand long ones.

## What to add for your own use

1. Write 30 to 50 questions from your own documents, with the right section for
   each. Include questions that have no answer and questions that two people
   with different access would ask.
2. Keep a part of the set aside. Tune on the rest, then run the held-out part
   once.
3. Add an answer rubric scored by people: correctness, completeness and safety,
   on a 1 to 5 scale.
4. Add hostile documents and run them against the model you will deploy.
5. Record p50 and p95 latency.
6. Run the set on a schedule and review every failure. A failure is a reason to
   change chunking, the cut-off or the prompt, or to fix the golden set.

## Objectives this serves

- Grounded answers cite the right passages.
- Search quality is tracked over time and guarded in CI.
- No passage reaches a caller, or leaves to a service, outside the approved
  boundary.
