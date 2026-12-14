"""Tokenizer shared by ingest and search, so the index and queries always match."""
import re
import unicodedata

_WORD = re.compile(r"\w+")


def fold(text: str) -> str:
    """Lowercase and strip accents, so 'Catálogo' and 'catalogo' are the same word."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def tokenize(text: str) -> list[str]:
    return _WORD.findall(fold(text))
