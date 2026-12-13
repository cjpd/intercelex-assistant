"""Ingest the sample documents and check BM25 search returns the right files."""
from pathlib import Path

import pytest

import tools.search as search
from config import settings
from knowledge.ingest import build_index

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture
def sample_index(tmp_path, monkeypatch):
    index_path = tmp_path / "index.pkl"
    n_chunks = build_index(docs_dir=str(SAMPLES), index_path=str(index_path))
    monkeypatch.setattr(settings, "index_path", str(index_path))
    monkeypatch.setattr(search, "_index_cache", None)
    return n_chunks


def test_ingest_indexes_samples(sample_index):
    assert sample_index > 0


@pytest.mark.parametrize(
    "query, expected_source",
    [
        ("urea price per bag", "product-catalog.md"),
        ("first aid eyes", "safety-urea.md"),
        ("side-dress corn V6", "application-guide.md"),
    ],
)
def test_search_finds_the_right_document(sample_index, query, expected_source):
    results = search.search_docs(query, top_k=3)
    assert results, f"no results for {query!r}"
    assert results[0]["source"] == expected_source
    assert all(r["score"] > 0 for r in results)


def test_search_with_no_matching_words_returns_nothing(sample_index):
    assert search.search_docs("zzqx blorf", top_k=3) == []


def test_missing_index_raises_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "index_path", str(tmp_path / "missing.pkl"))
    monkeypatch.setattr(search, "_index_cache", None)
    with pytest.raises(FileNotFoundError, match="knowledge.ingest"):
        search.search_docs("urea")
