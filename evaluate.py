"""Check that search finds the right section for a small set of questions.

python evaluate.py            # uses the index and RETRIEVER you have set up
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from retrievers import Retriever, get_retriever

GOLDEN = Path(__file__).resolve().parent / "eval" / "golden.json"


def evaluate(retriever: Retriever, golden: list[dict], k: int = 3) -> dict:
    """Recall@k and mean reciprocal rank, plus the questions that missed."""
    reciprocal_ranks, misses = [], []
    for item in golden:
        wanted = (item["source"], item["section"])
        found = [
            (p["source"], p["section"]) for p in retriever.search(item["question"], k=k)
        ]
        rank = found.index(wanted) + 1 if wanted in found else 0
        reciprocal_ranks.append(1 / rank if rank else 0.0)
        if not rank:
            misses.append(item["question"])
    total = len(golden)
    return {
        "questions": total,
        "k": k,
        "recall_at_k": round((total - len(misses)) / total, 3),
        "mrr_at_k": round(sum(reciprocal_ranks) / total, 3),
        "misses": misses,
    }


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--k", type=int, default=3)
    args = parser.parse_args()
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    print(json.dumps(evaluate(get_retriever(), golden, args.k), indent=2))


if __name__ == "__main__":
    main()
