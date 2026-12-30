"""Read documents, split them into passages, and write a local index.

python ingest.py                       # keyword index, no API key
python ingest.py --backend faiss       # also creates embeddings
python ingest.py --data path/to/docs
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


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


def load_passages(data_dir: Path) -> list[dict]:
    """Read every .md, .txt and .pdf file under ``data_dir``."""
    passages = []
    for path in sorted(p for p in data_dir.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix == ".md":
            sections = split_sections(path.read_text(encoding="utf-8"))
        elif suffix == ".txt":
            sections = [("", path.read_text(encoding="utf-8").strip())]
        elif suffix == ".pdf":
            sections = [("", read_pdf(path).strip())]
            if not sections[0][1]:
                print(f"Skipped {path.name}: no text found (a scan needs OCR first).")
        else:
            continue
        source = path.relative_to(data_dir).as_posix()
        for title, body in sections:
            for chunk in chunk_text(body):
                passages.append({"text": chunk, "source": source, "section": title})
    return passages


def build_index(data_dir: Path, index_dir: Path, backend: str) -> int:
    if not data_dir.is_dir():
        raise SystemExit(f"Folder not found: {data_dir}")
    passages = load_passages(data_dir)
    if not passages:
        raise SystemExit(f"No .md, .txt or .pdf text found in {data_dir}")

    index_dir.mkdir(parents=True, exist_ok=True)
    meta: dict = {"embedding_model": None, "docs": passages}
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
