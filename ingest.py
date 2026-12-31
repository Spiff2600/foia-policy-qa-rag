"""Read documents, split them into passages, and write a local index.

python ingest.py                       # keyword index, no API key
python ingest.py --backend faiss       # also creates embeddings
python ingest.py --data path/to/docs

Each document needs an access label in ``access.json`` in the data folder: the
list of groups that may read it. A document with no label is not indexed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

from access import normalize_groups
from guard import injection_flags

ROOT = Path(__file__).resolve().parent
ACCESS_FILE = "access.json"
INDEX_FORMAT = 2  # 2 added passage ids and access labels
SUPPORTED = {".md", ".txt", ".pdf"}


def chunk_text(text: str, chunk_size: int = 1200, overlap: int = 120) -> list[str]:
    """Split text into overlapping pieces of at most ``chunk_size`` characters."""
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap must be at least 0 and smaller than chunk_size")
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown at its headings. Returns (heading, body) pairs."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        heading = re.match(r"#{1,6}\s+(.+?)\s*$", line)
        if heading:
            sections.append((heading.group(1), []))
        else:
            sections[-1][1].append(line)
    pairs = [(title, "\n".join(body).strip()) for title, body in sections]
    return [(title, body) for title, body in pairs if body]


def read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def load_labels(data_dir: Path) -> dict[str, list[str]]:
    """Read ``access.json``: which groups may read each document.

    The labels live beside the documents, not inside them, so the text of a
    document cannot set its own label. A missing file means no labels. A label
    that is not a non-empty list of valid group names stops the build.
    """
    path = data_dir / ACCESS_FILE
    if not path.exists():
        return {}
    try:
        documents = json.loads(path.read_text(encoding="utf-8"))["documents"]
        if not isinstance(documents, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise SystemExit(
            f'{path}: expected {{"documents": {{"file name": ["group", ...]}}}}'
        ) from None
    labels = {}
    for source, label in documents.items():
        try:
            if not isinstance(label, list) or not label:
                raise ValueError("the label must be a non-empty list of group names")
            labels[source] = sorted(normalize_groups(label))
        except ValueError as exc:
            raise SystemExit(f"{ACCESS_FILE}: bad label for {source}: {exc}") from None
    return labels


def load_passages(
    data_dir: Path, labels: dict[str, list[str]]
) -> tuple[list[dict], list[str]]:
    """Read every labeled .md, .txt and .pdf file under ``data_dir``.

    Returns the passages and the names of the files skipped for having no label.
    Skipped files are not opened.
    """
    passages, unlabeled = [], []
    for path in sorted(p for p in data_dir.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED:
            continue
        source = path.relative_to(data_dir).as_posix()
        if source not in labels:
            unlabeled.append(source)
            continue
        if suffix == ".md":
            sections = split_sections(path.read_text(encoding="utf-8"))
        elif suffix == ".txt":
            sections = [("", path.read_text(encoding="utf-8").strip())]
        else:
            sections = [("", read_pdf(path).strip())]
            if not sections[0][1]:
                print(f"Skipped {path.name}: no text found (a scan needs OCR first).")
        number = 0
        for title, body in sections:
            for chunk in chunk_text(body):
                # The number restarts in each document. One running number for
                # the whole corpus would show gaps to a caller who can read only
                # some documents.
                number += 1
                passages.append(
                    {
                        "passage_id": f"{source}#{number}",
                        "text": chunk,
                        "source": source,
                        "section": title,
                        "groups": labels[source],
                    }
                )
    return passages, unlabeled


def build_index(data_dir: Path, index_dir: Path, backend: str) -> int:
    if not data_dir.is_dir():
        raise SystemExit(f"Folder not found: {data_dir}")
    labels = load_labels(data_dir)
    passages, unlabeled = load_passages(data_dir, labels)
    for source in unlabeled:
        print(f"Skipped {source}: no access label in {ACCESS_FILE}.")
    if not passages and unlabeled:
        raise SystemExit(
            f"Nothing was indexed: no document in {data_dir} has an access label. "
            f"Add {ACCESS_FILE} to that folder (see the README) and run this again."
        )
    if not passages:
        raise SystemExit(f"No .md, .txt or .pdf text found in {data_dir}")
    for passage in passages:
        flags = injection_flags(passage["text"])
        if flags:
            print(
                f"Flagged {passage['passage_id']}: reads like instructions to a "
                f"model ({', '.join(flags)}). It stays searchable and is never "
                "sent to a model."
            )

    index_dir.mkdir(parents=True, exist_ok=True)
    meta: dict = {"format": INDEX_FORMAT, "embedding_model": None, "docs": passages}
    faiss_path = index_dir / "faiss.index"

    if backend == "faiss":
        import faiss
        import numpy as np

        from llm import DEFAULT_EMBEDDING_MODEL, embed_texts

        model = os.getenv("EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL
        vectors = np.array(
            embed_texts([p["text"] for p in passages], model=model), dtype="float32"
        )
        faiss.normalize_L2(vectors)
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        faiss.write_index(index, str(faiss_path))
        meta["embedding_model"] = model
    else:
        # An old vector file would no longer match these passages.
        faiss_path.unlink(missing_ok=True)

    (index_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return len(passages)


def main() -> None:
    load_dotenv()
    configured = (os.getenv("RETRIEVER") or "keyword").strip().lower()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--index", type=Path, default=ROOT / "index")
    parser.add_argument(
        "--backend",
        choices=["keyword", "faiss"],
        default="faiss" if configured == "faiss" else "keyword",
    )
    args = parser.parse_args()
    count = build_index(args.data, args.index, args.backend)
    print(f"Indexed {count} passages from {args.data} ({args.backend}).")


if __name__ == "__main__":
    main()
