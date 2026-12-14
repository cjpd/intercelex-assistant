"""Ingest: Excel rows, accent folding, Drive citations and bad files."""
import json
import pickle

from openpyxl import Workbook

from knowledge.ingest import build_index
from knowledge.text import tokenize


def _chunks(index_path):
    with open(index_path, "rb") as f:
        return pickle.load(f)["chunks"]


def test_tokenize_folds_accents_and_case():
    assert tokenize("Catálogo FÓRMULA niño") == ["catalogo", "formula", "nino"]


def test_xlsx_rows_are_labeled_with_headers(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.title = "Precios"
    ws.append(["Producto", "Precio USD"])
    ws.append(["GreenGrow 20-20-20", 45.0])
    ws.append(["SoilMax Urea", 38.5])
    wb.save(docs / "prices.xlsx")

    build_index(docs_dir=str(docs), index_path=str(tmp_path / "i.pkl"))
    text = _chunks(tmp_path / "i.pkl")[0]["text"]

    assert "Sheet: Precios" in text
    assert "Producto: GreenGrow 20-20-20 | Precio USD: 45" in text
    assert "Producto: SoilMax Urea | Precio USD: 38.5" in text


def test_drive_manifest_gives_name_and_link(tmp_path):
    docs = tmp_path / "drive_docs"
    docs.mkdir()
    (docs / "ProgramaDemo__abc123.txt").write_text("Programa de abonado floral " * 20, encoding="utf-8")
    (docs / ".manifest.json").write_text(json.dumps({
        "abc123": {"name": "Programa Demo", "local": "ProgramaDemo__abc123.txt",
                   "modifiedTime": "x", "link": "https://drive.test/abc123", "path": "Programs"},
    }), encoding="utf-8")

    build_index(docs_dir=str(docs), index_path=str(tmp_path / "i.pkl"))
    chunk = _chunks(tmp_path / "i.pkl")[0]

    assert chunk["source"] == "Programa Demo"
    assert chunk["link"] == "https://drive.test/abc123"


def test_bad_file_is_reported_and_others_still_indexed(tmp_path, capsys):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "broken.pdf").write_bytes(b"not really a pdf")
    (docs / "scan.txt").write_text("x", encoding="utf-8")
    (docs / "good.md").write_text("Urea 46-0-0 price list " * 20, encoding="utf-8")

    n = build_index(docs_dir=str(docs), index_path=str(tmp_path / "i.pkl"))
    out = capsys.readouterr().out

    assert n > 0
    assert "FAILED: broken.pdf" in out
    assert "scan.txt" in out  # flagged as little or no text
    assert {c["source"] for c in _chunks(tmp_path / "i.pkl")} == {"good.md", "scan.txt"}


def test_title_and_folder_are_searchable(tmp_path, monkeypatch):
    """A short table whose crop name is only in the file title must still be found."""
    import json
    from knowledge.ingest import build_index
    import tools.search as search

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "Melon Program__abc.txt").write_text("Week 1: SoilMax 2 L/ha. Week 3: GreenGrow 1 L/ha.", encoding="utf-8")
    (docs / "Other__def.txt").write_text("General notes about melon prices and other things.", encoding="utf-8")
    for i in range(4):  # BM25 needs a few documents: with 2, a word in one of them weighs 0
        (docs / f"filler{i}.txt").write_text(f"Unrelated sheet {i} about soil and water.", encoding="utf-8")
    (docs / ".manifest.json").write_text(json.dumps({
        "abc": {"name": "Melon Program.pdf", "local": "Melon Program__abc.txt",
                "link": "https://drive.test/abc", "path": "Programs"},
        "def": {"name": "Other.pdf", "local": "Other__def.txt",
                "link": "https://drive.test/def", "path": "Misc"},
    }), encoding="utf-8")
    index = tmp_path / "index.pkl"
    build_index(docs_dir=str(docs), index_path=str(index))

    monkeypatch.setattr(search.settings, "index_path", str(index))
    monkeypatch.setattr(search, "_index_cache", None)
    results = search.search_docs("melon program")
    assert results[0]["source"] == "Melon Program.pdf"
    assert results[0]["folder"] == "Programs"


def test_low_text_counts_pdf_text_per_page():
    from knowledge.ingest import is_low_text
    assert is_low_text(50)                    # almost empty file
    assert not is_low_text(300)               # short text file is fine
    assert is_low_text(300, pdf_pages=1)      # one-page PDF that is mostly an image
    assert not is_low_text(3000, pdf_pages=2) # normal text PDF
    assert is_low_text(4000, pdf_pages=17)    # long slide deck of pictures
