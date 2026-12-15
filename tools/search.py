"""BM25 keyword search over the local document index.

Returns the top-k matching chunks with their source filename.
v1.1 upgrade: replace load_index / _search with a ChromaDB collection query —
the tool definition exposed to Claude stays identical.
"""
import pickle
from pathlib import Path

from rank_bm25 import BM25Okapi

from config import settings
from knowledge.text import tokenize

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


def reset_cache() -> None:
    """Forget the loaded index, so the next search reads the rebuilt file."""
    global _index_cache
    _index_cache = None


def search_docs(query: str, top_k: int = 5) -> list[dict]:
    """Return the top_k most relevant document chunks for the query.

    Each result: {"text": str, "source": str, "score": float} plus "link" for Drive files
    """
    idx = _load_index()
    bm25: BM25Okapi = idx["bm25"]
    chunks: list[dict] = idx["chunks"]

    scores = bm25.get_scores(tokenize(query))
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)

    results = []
    for i, score in ranked[:top_k]:
        if score > 0:
            results.append({**chunks[i], "score": round(float(score), 3)})
    return results
