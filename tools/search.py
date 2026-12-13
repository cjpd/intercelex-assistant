"""BM25 keyword search over the local document index.

Returns the top-k matching chunks with their source filename.
v1.1 upgrade: replace load_index / _search with a ChromaDB collection query —
the tool definition exposed to Claude stays identical.
"""
import pickle
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from config import settings

_index_cache: dict | None = None


def _load_index() -> dict:
    global _index_cache
    if _index_cache is None:
        path = Path(settings.index_path)
        if not path.exists():
            raise FileNotFoundError(
                f"Index not found at {path}. Run: python -m knowledge.ingest"
            )
        with open(path, "rb") as f:
            _index_cache = pickle.load(f)
    return _index_cache


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def search_docs(query: str, top_k: int = 5) -> list[dict]:
    """Return the top_k most relevant document chunks for the query.

    Each result: {"text": str, "source": str, "score": float}
    """
    idx = _load_index()
    bm25: BM25Okapi = idx["bm25"]
    chunks: list[dict] = idx["chunks"]

    scores = bm25.get_scores(_tokenize(query))
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)

    results = []
    for i, score in ranked[:top_k]:
        if score > 0:
            results.append({**chunks[i], "score": round(float(score), 3)})
    return results
