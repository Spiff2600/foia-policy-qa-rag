import os, pathlib, json, faiss, numpy as np
from dotenv import load_dotenv
from openai import OpenAI
from pypdf import PdfReader

load_dotenv()

DATA_DIR = pathlib.Path("./data")
INDEX_DIR = pathlib.Path("./index")
INDEX_DIR.mkdir(exist_ok=True, parents=True)

def embed_texts(texts):
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), base_url=os.getenv("OPENAI_BASE_URL") or None)
    emb_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    resp = client.embeddings.create(model=emb_model, input=texts)
    return [r.embedding for r in resp.data]

def chunk_text(text, chunk_size=1200, overlap=120):
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        start = end - overlap
        if start < 0:
            start = 0
    return chunks

def load_files(data_path: pathlib.Path):
    docs = []
    for p in data_path.glob("**/*"):
        if p.is_dir(): 
            continue
        if p.suffix.lower() in [".pdf"]:
            reader = PdfReader(str(p))
            txt = "\n".join(page.extract_text() or "" for page in reader.pages)
            docs.append((str(p), txt))
        elif p.suffix.lower() in [".md", ".txt"]:
            docs.append((str(p), p.read_text(encoding="utf-8")))
    return docs

def main():
    data_path = DATA_DIR
    docs = load_files(data_path)
    print(f"Loaded {len(docs)} file(s).")
    all_chunks = []
    for src, txt in docs:
        for c in chunk_text(txt):
            all_chunks.append({"text": c, "source": src})
    print(f"Chunked into {len(all_chunks)} passages.")
    vecs = embed_texts([c["text"] for c in all_chunks])
    d = len(vecs[0])
    index = faiss.IndexFlatIP(d)
    x = np.array(vecs).astype('float32')
    faiss.normalize_L2(x)
    index.add(x)
    faiss.write_index(index, str(INDEX_DIR / "faiss.index"))
    with open(INDEX_DIR / "meta.json", "w", encoding="utf-8") as f:
        json.dump({"dim": d, "docs": all_chunks}, f)
    print("Index built.")

if __name__ == "__main__":
    main()
