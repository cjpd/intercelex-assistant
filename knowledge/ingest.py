"""Parse documents from the local docs/ folder and build a BM25 search index.

Supports PDF, DOCX, TXT and MD (not legacy .doc). Run this whenever new documents are added:
    python -m knowledge.ingest

v1.1 upgrade path: swap _extract_text() for Drive API calls and BM25Index
for a ChromaDB collection — the rest of the pipeline stays the same.
"""
import pickle
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from config import settings

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150


def _extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        from docx import Document
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")
    return ""


def _chunk(text: str, source: str) -> list[dict]:
    chunks, start = [], 0
    while start < len(text):
        end = start + CHUNK_CHARS
        snippet = text[start:end].strip()
        if snippet:
            chunks.append({"text": snippet, "source": source})
        start = end - CHUNK_OVERLAP
    return chunks


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def build_index(docs_dir: str = None, index_path: str = None) -> int:
    docs_dir = Path(docs_dir or settings.docs_dir)
    index_path = Path(index_path or settings.index_path)
    index_path.parent.mkdir(parents=True, exist_ok=True)

    chunks: list[dict] = []
    for path in sorted(docs_dir.rglob("*")):
        if path.suffix.lower() not in (".pdf", ".docx", ".txt", ".md"):
            continue
        text = _extract_text(path)
        if text.strip():
            chunks.extend(_chunk(text, source=path.name))

    if not chunks:
        print("No documents found. Add files to:", docs_dir)
        return 0

    corpus = [_tokenize(c["text"]) for c in chunks]
    bm25 = BM25Okapi(corpus)

    with open(index_path, "wb") as f:
        pickle.dump({"bm25": bm25, "chunks": chunks}, f)

    print(f"Indexed {len(chunks)} chunks from {docs_dir}")
    return len(chunks)


if __name__ == "__main__":
    build_index()
