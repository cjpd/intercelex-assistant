"""Parse documents from a folder and build a BM25 search index.

Supports PDF, DOCX, XLSX, TXT and MD (not legacy .doc or .xls). Run this
whenever documents change:
    python -m knowledge.ingest

The folder is DOCS_DIR (local files, or the Drive sync folder). If the folder
holds a Drive sync manifest, each chunk cites the Drive file name and link.

v1.1 upgrade path: swap BM25 for a ChromaDB collection; the rest stays the same.
"""
import json
import pickle
from pathlib import Path

from rank_bm25 import BM25Okapi

from config import settings
from knowledge.text import tokenize

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
SUPPORTED = (".pdf", ".docx", ".xlsx", ".txt", ".md")
LOW_TEXT_CHARS = 200  # below this, the file is probably scanned or image-only
MANIFEST_NAME = ".manifest.json"


def _cell(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _xlsx_text(path: Path) -> str:
    """One line per row, each value labeled with its column header.

    Labels keep a price next to its product name even when a chunk boundary
    falls between the header row and the data.
    """
    from openpyxl import load_workbook

    wb = load_workbook(str(path), read_only=True, data_only=True)
    lines = []
    try:
        for ws in wb.worksheets:
            headers = None
            for row in ws.iter_rows(values_only=True):
                values = [_cell(v) if v is not None else "" for v in row]
                if not any(values):
                    continue
                if headers is None:
                    headers = values
                    lines.append(f"Sheet: {ws.title}")
                    continue
                parts = []
                for i, v in enumerate(values):
                    if not v:
                        continue
                    h = headers[i] if i < len(headers) and headers[i] else f"Column {i + 1}"
                    parts.append(f"{h}: {v}")
                lines.append(" | ".join(parts))
    finally:
        wb.close()
    return "\n".join(lines)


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
    if suffix == ".xlsx":
        return _xlsx_text(path)
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")
    return ""


def _chunk(text: str, source: str, link: str | None = None) -> list[dict]:
    chunks, start = [], 0
    while start < len(text):
        end = start + CHUNK_CHARS
        snippet = text[start:end].strip()
        if snippet:
            chunk = {"text": snippet, "source": source}
            if link:
                chunk["link"] = link
            chunks.append(chunk)
        start = end - CHUNK_OVERLAP
    return chunks


def _drive_names(docs_dir: Path) -> dict[str, dict]:
    """Map local filename -> {name, link} from a Drive sync manifest, if any."""
    path = docs_dir / MANIFEST_NAME
    if not path.exists():
        return {}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return {e["local"]: {"name": e["name"], "link": e.get("link")} for e in manifest.values()}


def build_index(docs_dir: str = None, index_path: str = None) -> int:
    docs_dir = Path(docs_dir or settings.docs_dir)
    index_path = Path(index_path or settings.index_path)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    drive = _drive_names(docs_dir)

    chunks: list[dict] = []
    failed, low_text = [], []
    for path in sorted(docs_dir.rglob("*")):
        if path.name.startswith(".") or path.suffix.lower() not in SUPPORTED:
            continue
        info = drive.get(path.name, {})
        source = info.get("name") or path.name
        try:
            text = _extract_text(path)
        except Exception as e:  # one bad file must not stop the whole ingest
            failed.append(f"{source}: {type(e).__name__}: {e}")
            continue
        if len(text.strip()) < LOW_TEXT_CHARS:
            low_text.append(source)
        if text.strip():
            chunks.extend(_chunk(text, source=source, link=info.get("link")))

    for line in failed:
        print("FAILED:", line)
    if low_text:
        print(f"Little or no text in {len(low_text)} file(s), probably scanned or image-only "
              "(these need OCR to be searchable):")
        for name in low_text:
            print("  -", name)

    if not chunks:
        print("No documents found. Add files to:", docs_dir)
        return 0

    corpus = [tokenize(c["text"]) for c in chunks]
    bm25 = BM25Okapi(corpus)

    with open(index_path, "wb") as f:
        pickle.dump({"bm25": bm25, "chunks": chunks}, f)

    print(f"Indexed {len(chunks)} chunks from {docs_dir}")
    return len(chunks)


if __name__ == "__main__":
    build_index()
