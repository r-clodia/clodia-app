"""Chunking of the built-in RAG engine (clodia-platform#769), copied unchanged
from rag-search's `ingest.py` (`chunk_pdf`, `chunk_text`, `clean_text`), so a
document re-ingested natively is cut exactly where rag-search cut it."""
import re

from pypdf import PdfReader

# Target dimensione chunk (caratteri). Un chunk = pezzo di testo semanticamente
# coeso sotto una sezione; abbastanza grande da avere contesto, abbastanza
# piccolo da essere un "ago" recuperabile.
CHUNK_TARGET = 1200
CHUNK_MAX = 1800

# Euristica header di sezione. Cattura:
#   - "ARTICLE 6", "ARTICLE 6a"
#   - numerazioni "6", "6.2", "6.2.A", "6.2.A.2"
#   - "ANNEX 5", "SECTION 3"
# Il match deve stare a inizio riga ed essere seguito da spazio + testo (titolo).
HEADER_RE = re.compile(
    r"^\s*("
    r"ARTICLE\s+\d+[a-z]?"
    r"|ANNEX\s+[0-9IVX]+"
    r"|SECTION\s+\d+"
    r"|\d+(?:\.\d+){0,4}(?:\.[A-Z](?:\.\d+)?)?"
    r")\s+(?=\S)"
)


def _iter_pages(path):
    reader = PdfReader(path)
    for i, page in enumerate(reader.pages, start=1):
        yield i, (page.extract_text() or "")


def _clean_section(raw):
    # normalizza il match dell'header a un id compatto (es. "6.2.A.2", "ARTICLE 6")
    return re.sub(r"\s+", " ", raw).strip()


def chunk_pdf(path):
    """Ritorna lista di dict {section, page, ordinal, text}."""
    chunks = []
    current_section = None
    buf = []
    buf_len = 0
    buf_page = 1
    buf_section = None
    ordinal = 0

    def flush():
        nonlocal buf, buf_len, ordinal
        text = " ".join(buf).strip()
        buf = []
        buf_len = 0
        text = clean_text(text)
        if not text:
            return
        chunks.append(
            {
                "section": buf_section,
                "page": buf_page,
                "ordinal": ordinal,
                "text": text,
            }
        )
        ordinal += 1

    for page_no, page_text in _iter_pages(path):
        for line in page_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            m = HEADER_RE.match(stripped)
            if m and len(stripped) < 120:
                # nuova sezione: chiudi il buffer corrente prima di cambiare
                flush()
                current_section = _clean_section(m.group(1))
            if not buf:
                buf_page = page_no
                buf_section = current_section
            buf.append(stripped)
            buf_len += len(stripped) + 1
            if buf_len >= CHUNK_TARGET:
                # chiudi al raggiungimento del target (salvo header appena aperto)
                flush()
                buf_page = page_no
                buf_section = current_section
    flush()

    # merge di chunk minuscoli col precedente (rumore da estrazione PDF)
    merged = []
    for c in chunks:
        if merged and len(c["text"]) < 120 and merged[-1]["section"] == c["section"]:
            if len(merged[-1]["text"]) + len(c["text"]) < CHUNK_MAX:
                merged[-1]["text"] += " " + c["text"]
                continue
        merged.append(c)
    for i, c in enumerate(merged):
        c["ordinal"] = i
    return merged


def clean_text(text):
    """PostgreSQL text cannot hold NUL bytes: some PDFs extract with them."""
    return (text or "").replace("\x00", "")


def chunk_text(text, target=CHUNK_TARGET, hard=CHUNK_MAX):
    """Plain text → chunks of about `target` characters, cut at paragraph,
    then line, then sentence boundaries; never longer than `hard`."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", clean_text(text)) if p.strip()]
    pieces = []
    for p in paras:
        if len(p) <= hard:
            pieces.append(p)
            continue
        for part in re.split(r"(?<=[.!?])\s+|\n", p):
            part = part.strip()
            while len(part) > hard:
                pieces.append(part[:hard])
                part = part[hard:]
            if part:
                pieces.append(part)
    chunks, buf = [], ""
    for piece in pieces:
        if buf and len(buf) + 1 + len(piece) > target:
            chunks.append(buf)
            buf = piece
        else:
            buf = f"{buf}\n{piece}" if buf else piece
    if buf:
        chunks.append(buf)
    return [{"section": None, "page": None, "ordinal": i, "text": c}
            for i, c in enumerate(chunks)]
