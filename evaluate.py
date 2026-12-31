"""Measure search on the golden set: recall, rank, refusals and permission cases.

python evaluate.py              # the index and RETRIEVER you have set up
python evaluate.py --compare    # keyword search before and after the stemmer
                                # and the cut-off, as a table

Exits with status 1 when a result is below its threshold, so CI can guard it.

The golden set has four kinds of question:

- ``lookup`` and ``paraphrase``: one caller, one right section. Counted in
  recall at k and mean reciprocal rank.
- ``no_answer``: nothing in the corpus answers it. Correct means search returns
  no passage at all.
- ``permission``: one question, two callers. Passes when the ``allowed`` caller
  gets the right section in the top k and the ``denied`` caller gets no passage
  from that document at any rank.

Every search the run makes is also checked against ``data/access.json``. A
passage from a document the caller may not read counts as a leak.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from identity import demo_caller
from retrievers import INDEX_DIR, KeywordRetriever, Retriever, get_retriever, load_meta

ROOT = Path(__file__).resolve().parent
GOLDEN = ROOT / "eval" / "golden.json"
LABELS = ROOT / "data" / "access.json"
DEEP = 50  # how far down the ranking to look for a passage that should be hidden

# A run fails below these. Recall and refusals sit a little under what keyword
# search measured on the sample corpus (see the README), so a real regression
# trips them. The permission rate and the leak count have no slack.
THRESHOLDS = {
    "recall_at_k": 0.85,
    "correct_refusal_rate": 0.7,
    "permission_pass_rate": 1.0,
}
MAX_LEAKED_PASSAGES = 0


def load_golden() -> list[dict]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def load_labels() -> dict[str, list[str]]:
    return json.loads(LABELS.read_text(encoding="utf-8"))["documents"]


def _rate(hits: int, total: int) -> float | None:
    return round(hits / total, 3) if total else None


def _score(
    retriever: Retriever, items: list[dict], k: int, labels: dict | None
) -> dict:
    leaked = 0

    def search(question: str, user: str, depth: int) -> list[dict]:
        nonlocal leaked
        groups = demo_caller(user).groups
        found = retriever.search(question, groups, k=depth)
        if labels is not None:
            leaked += sum(
                1 for p in found if not set(labels.get(p["source"], [])) & groups
            )
        return found

    reciprocal_ranks, misses = [], []
    refusals, wrong_refusals = 0, []
    permission_passes, permission_failures = 0, []
    answerable = [i for i in items if i["type"] in ("lookup", "paraphrase")]
    no_answer = [i for i in items if i["type"] == "no_answer"]
    permission = [i for i in items if i["type"] == "permission"]

    for item in answerable:
        wanted = (item["source"], item["section"])
        found = [
            (p["source"], p["section"])
            for p in search(item["question"], item["caller"], k)
        ]
        rank = found.index(wanted) + 1 if wanted in found else 0
        reciprocal_ranks.append(1 / rank if rank else 0.0)
        if not rank:
            misses.append(item["id"])

    for item in no_answer:
        if search(item["question"], item["caller"], k):
            wrong_refusals.append(item["id"])
        else:
            refusals += 1

    for item in permission:
        wanted = (item["source"], item["section"])
        allowed = search(item["question"], item["allowed"], k)
        denied = search(item["question"], item["denied"], DEEP)
        shown = wanted in [(p["source"], p["section"]) for p in allowed]
        hidden = all(p["source"] != item["source"] for p in denied)
        if shown and hidden:
            permission_passes += 1
        else:
            permission_failures.append(item["id"])

    return {
        "questions": len(items),
        "answerable": len(answerable),
        "recall_at_k": _rate(len(answerable) - len(misses), len(answerable)),
        "mrr_at_k": (
            round(sum(reciprocal_ranks) / len(answerable), 3) if answerable else None
        ),
        "no_answer": len(no_answer),
        "correct_refusal_rate": _rate(refusals, len(no_answer)),
        "permission": len(permission),
        "permission_pass_rate": _rate(permission_passes, len(permission)),
        "leaked_passages": leaked,
        "misses": misses,
        "wrong_refusals": wrong_refusals,
        "permission_failures": permission_failures,
    }


def evaluate(
    retriever: Retriever, golden: list[dict], k: int = 3, labels: dict | None = None
) -> dict:
    """Score the whole set, then each split on its own."""
    report = {"k": k, **_score(retriever, golden, k, labels)}
    report["by_split"] = {}
    for split in sorted({item["split"] for item in golden}):
        part = _score(retriever, [i for i in golden if i["split"] == split], k, labels)
        report["by_split"][split] = {
            name: part[name]
            for name in (
                "questions",
                "recall_at_k",
                "mrr_at_k",
                "correct_refusal_rate",
                "permission_pass_rate",
            )
        }
    return report


def failures(report: dict) -> list[str]:
    """One line for each result that is below its threshold."""
    lines = []
    for name, minimum in THRESHOLDS.items():
        value = report[name]
        if value is not None and value < minimum:
            lines.append(f"{name} is {value}, below the threshold {minimum}")
    if report["leaked_passages"] > MAX_LEAKED_PASSAGES:
        lines.append(f"leaked_passages is {report['leaked_passages']}, it must be 0")
    return lines


VARIANTS = {
    "before": {"stem_words": False, "min_coverage": 0.0},
    "stemmer": {"stem_words": True, "min_coverage": 0.0},
    "stemmer + cut-off": {},
}


def compare(index_dir: Path, golden: list[dict], k: int = 3) -> list[dict]:
    """Keyword search three ways, to show what each change did."""
    docs = load_meta(index_dir)["docs"]
    labels = load_labels()
    return [
        {
            "variant": name,
            **evaluate(KeywordRetriever(docs, **options), golden, k, labels),
        }
        for name, options in VARIANTS.items()
    ]


def compare_table(rows: list[dict]) -> str:
    k = rows[0]["k"]
    lines = [
        f"| Keyword search | Recall@{k} | MRR@{k} | Correct refusals "
        "| Permission cases | Leaked passages |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        found = row["answerable"] - len(row["misses"])
        refused = row["no_answer"] - len(row["wrong_refusals"])
        passed = row["permission"] - len(row["permission_failures"])
        lines.append(
            f"| {row['variant']} "
            f"| {row['recall_at_k']} ({found}/{row['answerable']}) "
            f"| {row['mrr_at_k']} "
            f"| {row['correct_refusal_rate']} ({refused}/{row['no_answer']}) "
            f"| {row['permission_pass_rate']} ({passed}/{row['permission']}) "
            f"| {row['leaked_passages']} |"
        )
    return "\n".join(lines)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument(
        "--compare",
        action="store_true",
        help="keyword search before and after the stemmer and the cut-off",
    )
    args = parser.parse_args()
    golden = load_golden()
    if args.compare:
        print(compare_table(compare(INDEX_DIR, golden, args.k)))
        return
    report = evaluate(get_retriever(), golden, args.k, load_labels())
    print(json.dumps(report, indent=2))
    problems = failures(report)
    for line in problems:
        print(f"FAILED: {line}")
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
