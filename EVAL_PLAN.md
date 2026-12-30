# Lightweight Evaluation Plan (RAG/Assistant)

This is a plan to adapt. What exists today is `evaluate.py`, which checks search on 10 questions.

**Objectives**
- Verify that grounded answers cite correct passages.
- Track retrieval quality and answer helpfulness.
- Ensure no data egress outside approved boundaries.

**Signals**
- Retrieval metrics: Recall@k, MRR@k (small golden set)
- Answer quality: 1–5 rubric (correctness, completeness, safety)
- Latency: p50/p95

**Process**
1. Create a 30–50 question golden set with canonical answers and citations.
2. Run nightly eval (QA pairs) against the index.
3. Review failures; update chunking, prompts, or function tools.
