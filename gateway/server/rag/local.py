"""The built-in RAG store (clodia-platform#769): SQLite + sqlite-vec.

`<data>/rag/rag.db`, WAL. The tables mirror rag-search's `schema.sql`
(`collections` gains `embed_model`), and the vectors live in a `vec0` table
partitioned by collection, cosine distance. Function names, arguments and
return shapes are those of rag-search (`ingest.py` and the service's routes),
so `eu_corpus` callers see no change.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from clodia_common import paths as _paths

from . import chunking, embed, model

DEFAULT_COLLECTION = "eu-normativa"
#: Provenance of a document (clodia-platform#600), as the topic files.
PROVENANCES = ("trusted", "untrusted", "agent")
#: Chunks per page of `list_chunks`: a ceiling, not the client's default.
MAX_CHUNKS_PAGE = 200
#: KNN over-fetch: rows are filtered after the vector search (status, doc).
OVERFETCH = 8

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS collections (
    name        TEXT PRIMARY KEY,
    tier        TEXT NOT NULL DEFAULT 'SEAL-0',
    embed_model TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY,
    collection  TEXT NOT NULL REFERENCES collections(name) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    version     TEXT NOT NULL,
    source_url  TEXT,
    hash        TEXT,
    status      TEXT NOT NULL DEFAULT 'active',
    ingested_at TEXT NOT NULL,
    provenance  TEXT NOT NULL DEFAULT 'trusted',
    source      TEXT,
    UNIQUE (collection, name, version)
);
CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    collection  TEXT NOT NULL,
    section     TEXT,
    page        INTEGER,
    ordinal     INTEGER,
    text        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks (document_id);
CREATE INDEX IF NOT EXISTS chunks_collection_idx ON chunks (collection);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vec USING vec0(
    chunk_id INTEGER PRIMARY KEY,
    collection TEXT partition key,
    embedding float[{model.DIM}] distance_metric=cosine
);
"""

_ready: set[str] = set()
_write = threading.Lock()


class StaleEmbeddings(RuntimeError):
    """A collection's vectors were computed with another model: `rag reembed`."""


def db_path() -> Path:
    return _paths.rag() / "rag.db"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _db():
    import sqlite_vec
    path = db_path()
    _paths.make_private(path.parent)
    conn = sqlite3.connect(path, timeout=30)
    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        conn.execute("PRAGMA foreign_keys=ON")
        if str(path) not in _ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            _ready.add(str(path))
        yield conn
        conn.commit()
    finally:
        conn.close()


def _blob(vec) -> bytes:
    import numpy as np
    return np.asarray(vec, dtype=np.float32).tobytes()


def _embed(texts: list[str], role: str):
    """The one place vectors are computed; tests replace it."""
    return embed.encode(texts, role)


def _ensure_collection(conn, collection: str, tier: str = "SEAL-0") -> None:
    conn.execute("INSERT INTO collections (name, tier, embed_model, created_at) "
                 "VALUES (?,?,?,?) ON CONFLICT (name) DO NOTHING",
                 (collection, tier, model.model_id(), _now()))


def _check_model(conn, collection: str) -> None:
    row = conn.execute("SELECT embed_model FROM collections WHERE name=?",
                       (collection,)).fetchone()
    if row and row[0] != model.model_id():
        raise StaleEmbeddings(
            f"eu-rag-search: la collection '{collection}' ha vettori di {row[0]}, il "
            f"modello attuale è {model.model_id()}: serve il reembedding "
            "(cli.py rag reembed)")


# -- collections ------------------------------------------------------------------
def create_collection(collection: str, tier: str) -> dict:
    """Create a collection; an existing one keeps its tier (create-only)."""
    with _write, _db() as conn:
        _ensure_collection(conn, collection, tier)
        current = conn.execute("SELECT tier FROM collections WHERE name=?",
                               (collection,)).fetchone()[0]
    return {"collection": collection, "tier": current}


def set_collection_tier(collection: str, tier: str) -> dict:
    """Set a collection's tier, creating it if needed (#599)."""
    with _write, _db() as conn:
        _ensure_collection(conn, collection, tier)
        conn.execute("UPDATE collections SET tier=? WHERE name=?", (tier, collection))
    return {"collection": collection, "tier": tier}


def drop_collection(collection: str) -> dict:
    with _write, _db() as conn:
        n = conn.execute("SELECT count(*) FROM documents WHERE collection=?",
                         (collection,)).fetchone()[0]
        conn.execute("DELETE FROM chunk_vec WHERE chunk_id IN "
                     "(SELECT id FROM chunks WHERE collection=?)", (collection,))
        conn.execute("DELETE FROM chunks WHERE collection=?", (collection,))
        conn.execute("DELETE FROM documents WHERE collection=?", (collection,))
        conn.execute("DELETE FROM collections WHERE name=?", (collection,))
    return {"collection": collection, "documents_removed": n}


def list_collections() -> list[dict]:
    """[{collection, tier, documents, chunks, updated_at}]."""
    with _db() as conn:
        rows = conn.execute(
            """SELECT col.name, col.tier, count(DISTINCT d.id),
                      (SELECT count(*) FROM chunks c WHERE c.collection=col.name),
                      coalesce(max(d.ingested_at), col.created_at)
               FROM collections col LEFT JOIN documents d ON d.collection=col.name
               GROUP BY col.name ORDER BY col.name""").fetchall()
    return [{"collection": n, "tier": t, "documents": docs, "chunks": ch, "updated_at": ts}
            for n, t, docs, ch, ts in rows]


# -- documents ---------------------------------------------------------------------
def _store(collection: str, name: str, version: str, items: list[dict], *, digest: str,
           url: str | None, provenance: str, source: str | None, tier: str,
           supersede: bool, vectors=None) -> dict:
    if provenance not in PROVENANCES:
        raise ValueError(f"provenance: {', '.join(PROVENANCES)}")
    if vectors is None:
        vectors = _embed([c["text"] for c in items], "passage")
    with _write, _db() as conn:
        _ensure_collection(conn, collection, tier)
        _check_model(conn, collection)
        if supersede:
            conn.execute("UPDATE documents SET status='superseded' "
                         "WHERE collection=? AND name=? AND version<>?",
                         (collection, name, version))
        conn.execute(
            """INSERT INTO documents (collection, name, version, source_url, hash, status,
                                      ingested_at, provenance, source)
               VALUES (?,?,?,?,?,'active',?,?,?)
               ON CONFLICT (collection, name, version)
               DO UPDATE SET hash=excluded.hash, status='active', ingested_at=excluded.ingested_at,
                             provenance=excluded.provenance, source=excluded.source,
                             source_url=excluded.source_url""",
            (collection, name, version, url, digest, _now(), provenance, source))
        doc_id = conn.execute("SELECT id FROM documents WHERE collection=? AND name=? "
                              "AND version=?", (collection, name, version)).fetchone()[0]
        conn.execute("DELETE FROM chunk_vec WHERE chunk_id IN "
                     "(SELECT id FROM chunks WHERE document_id=?)", (doc_id,))
        conn.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
        for c, v in zip(items, vectors):
            cur = conn.execute(
                "INSERT INTO chunks (document_id, collection, section, page, ordinal, text) "
                "VALUES (?,?,?,?,?,?)",
                (doc_id, collection, c.get("section"), c.get("page"), c.get("ordinal"), c["text"]))
            conn.execute("INSERT INTO chunk_vec (chunk_id, collection, embedding) VALUES (?,?,?)",
                         (cur.lastrowid, collection, _blob(v)))
    return {"collection": collection, "name": name, "version": version,
            "chunks": len(items), "doc_id": doc_id}


def ingest_text(collection, name, version, text=None, chunks=None, source=None,
                provenance="trusted", tier=None, supersede=False, url=None) -> dict:
    """Text (or ready chunks [{text, section?}]) → one document with its
    provenance (#600). Idempotent per (collection, name, version)."""
    if provenance not in PROVENANCES:
        raise ValueError(f"provenance: {', '.join(PROVENANCES)}")
    if chunks:
        items = [{"section": c.get("section"), "page": None, "ordinal": i,
                  "text": chunking.clean_text(str(c.get("text") or "")).strip()}
                 for i, c in enumerate(chunks) if str(c.get("text") or "").strip()]
    else:
        items = chunking.chunk_text(text or "")
    if not items:
        raise ValueError("nessun testo da indicizzare")
    digest = hashlib.sha256("\n\x00".join(c["text"] for c in items).encode()).hexdigest()
    return _store(collection, name, version, items, digest=digest, url=url,
                  provenance=provenance, source=source, tier=tier or "SEAL-4",
                  supersede=supersede)


def ingest_file(path, name, version, url=None, supersede=False,
                collection=DEFAULT_COLLECTION, provenance="trusted") -> dict:
    """A PDF → section-aware chunks → one document. ValueError if empty."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"file non trovato: {path}")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    items = chunking.chunk_pdf(path)
    if not items:
        raise ValueError("nessun chunk estratto (PDF vuoto o non testuale?)")
    return _store(collection, name, version, items, digest=h.hexdigest(), url=url,
                  provenance=provenance, source=None, tier="SEAL-0", supersede=supersede)


def list_documents(collection=DEFAULT_COLLECTION) -> list[dict]:
    with _db() as conn:
        rows = conn.execute(
            """SELECT d.name, d.version, d.status, count(c.id), d.source_url, d.ingested_at,
                      d.provenance, d.source
               FROM documents d LEFT JOIN chunks c ON c.document_id=d.id
               WHERE d.collection=? GROUP BY d.id ORDER BY d.name, d.version""",
            (collection,)).fetchall()
    return [{"name": n, "version": v, "status": s, "chunks": cnt, "source_url": url,
             "ingested_at": ts, "provenance": prov, "source": src}
            for n, v, s, cnt, url, ts, prov, src in rows]


def list_chunks(collection, name, version=None, limit=50, offset=0) -> dict:
    """The chunks of ONE document, in reading order (#671). Without `version`,
    the active one (the latest ingested if none is). LookupError if absent."""
    limit = max(1, min(int(limit), MAX_CHUNKS_PAGE))
    offset = max(0, int(offset))
    with _db() as conn:
        if version is None:
            row = conn.execute(
                """SELECT id, version FROM documents WHERE collection=? AND name=?
                   ORDER BY (status='active') DESC, ingested_at DESC LIMIT 1""",
                (collection, name)).fetchone()
        else:
            row = conn.execute("SELECT id, version FROM documents WHERE collection=? AND name=? "
                               "AND version=?", (collection, name, version)).fetchone()
        if not row:
            raise LookupError(f"documento '{name}' non presente in '{collection}'")
        doc_id, ver = row
        total = conn.execute("SELECT count(*) FROM chunks WHERE document_id=?",
                             (doc_id,)).fetchone()[0]
        rows = conn.execute(
            """SELECT ordinal, section, page, text FROM chunks WHERE document_id=?
               ORDER BY ordinal IS NULL, ordinal, id LIMIT ? OFFSET ?""",
            (doc_id, limit, offset)).fetchall()
    return {"collection": collection, "name": name, "version": ver, "total": total,
            "limit": limit, "offset": offset,
            "chunks": [{"ordinal": o, "section": s, "page": p, "text": t}
                       for o, s, p, t in rows]}


def export_collection(collection):
    """Every row of a collection as dicts (JSONL), rag-search's `/export` shape:
    the collection, its documents, their chunks. `embedding` is the vector as
    text, as rag-search wrote it."""
    import numpy as np
    with _db() as conn:
        col = conn.execute("SELECT name, tier, created_at, embed_model FROM collections "
                           "WHERE name=?", (collection,)).fetchone()
        if col:
            yield {"type": "collection", "name": col[0], "tier": col[1],
                   "created_at": col[2], "embed_model": col[3]}
        for (i, n, v, url, h, st, ts, prov, src) in conn.execute(
                """SELECT id, name, version, source_url, hash, status, ingested_at,
                          provenance, source FROM documents WHERE collection=? ORDER BY id""",
                (collection,)).fetchall():
            yield {"type": "document", "id": i, "name": n, "version": v, "source_url": url,
                   "hash": h, "status": st, "ingested_at": ts, "provenance": prov,
                   "source": src}
        cur = conn.execute(
            """SELECT c.id, c.document_id, c.section, c.page, c.ordinal, c.text, v.embedding
               FROM chunks c JOIN chunk_vec v ON v.chunk_id=c.id
               WHERE c.collection=? ORDER BY c.document_id, c.ordinal, c.id""", (collection,))
        while True:
            batch = cur.fetchmany(500)
            if not batch:
                break
            for (i, d, sec, page, o, t, emb) in batch:
                vec = np.frombuffer(emb, dtype=np.float32)
                yield {"type": "chunk", "id": i, "document_id": d, "section": sec,
                       "page": page, "ordinal": o, "text": t,
                       "embedding": "[" + ",".join(f"{x:.6f}" for x in vec) + "]"}


def remove_document(name, version=None, collection=DEFAULT_COLLECTION) -> dict:
    """One version, or every version of `name`. {removed: [{collection, name,
    version, chunks}]}."""
    with _write, _db() as conn:
        q = ("SELECT d.id, d.version, count(c.id) FROM documents d "
             "LEFT JOIN chunks c ON c.document_id=d.id WHERE d.collection=? AND d.name=?")
        args: list = [collection, name]
        if version is not None:
            q += " AND d.version=?"
            args.append(version)
        rows = conn.execute(q + " GROUP BY d.id", args).fetchall()
        for doc_id, _v, _n in rows:
            conn.execute("DELETE FROM chunk_vec WHERE chunk_id IN "
                         "(SELECT id FROM chunks WHERE document_id=?)", (doc_id,))
            conn.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
            conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    return {"removed": [{"collection": collection, "name": name, "version": v, "chunks": n}
                        for _i, v, n in rows]}


# -- search ------------------------------------------------------------------------
_SELECT = ("SELECT d.name, d.version, c.section, c.page, c.text, d.provenance, d.source, c.id "
           "FROM chunks c JOIN documents d ON d.id=c.document_id ")


def search(q: str, k: int = 5, doc: str | None = None,
           collection: str = DEFAULT_COLLECTION) -> dict:
    """`{query, results: [{name, version, section, page, score, text, provenance,
    source}]}`, active documents only, best first; score = 1 - cosine distance."""
    k = max(1, min(int(k), 20))
    with _db() as conn:
        _check_model(conn, collection)
    qv = _blob(_embed([q], "query")[0])
    with _db() as conn:
        if doc:
            # One document: its chunks are few, an exact scan is cheaper than a
            # KNN that would have to over-fetch past every other document.
            rows = conn.execute(
                "SELECT d.name, d.version, c.section, c.page, c.text, d.provenance, d.source, "
                "vec_distance_cosine(v.embedding, ?) AS dist "
                "FROM chunks c JOIN documents d ON d.id=c.document_id "
                "JOIN chunk_vec v ON v.chunk_id=c.id "
                "WHERE d.status='active' AND c.collection=? AND d.name=? "
                "ORDER BY dist LIMIT ?", (qv, collection, doc, k)).fetchall()
        else:
            fetch = k * OVERFETCH
            hits = conn.execute(
                "SELECT chunk_id, distance FROM chunk_vec WHERE embedding MATCH ? "
                "AND k = ? AND collection = ?", (qv, fetch, collection)).fetchall()
            dist = dict(hits)
            rows = []
            if hits:
                marks = ",".join("?" * len(dist))
                for r in conn.execute(_SELECT + f"WHERE d.status='active' AND c.id IN ({marks})",
                                      list(dist)).fetchall():
                    rows.append((*r[:7], dist[r[7]]))
                rows.sort(key=lambda r: r[7])
                rows = rows[:k]
    return {"query": q, "results": [
        {"name": n, "version": v, "section": s, "page": p, "score": round(1.0 - float(d), 4),
         "text": t, "provenance": prov, "source": src}
        for n, v, s, p, t, prov, src, d in rows]}


# -- re-embedding ------------------------------------------------------------------
def reembed(collection: str | None = None, log=lambda *_: None) -> dict:
    """Recompute the vectors of every collection (or one) whose `embed_model`
    is not the current model, then stamp it. `{collection: chunks}`."""
    current = model.model_id()
    with _db() as conn:
        q = "SELECT name FROM collections WHERE embed_model<>?"
        args: list = [current]
        if collection:
            q += " AND name=?"
            args.append(collection)
        stale = [r[0] for r in conn.execute(q, args).fetchall()]
    done = {}
    for name in stale:
        with _db() as conn:
            rows = conn.execute("SELECT id, text FROM chunks WHERE collection=? ORDER BY id",
                                (name,)).fetchall()
        for i in range(0, len(rows), embed.BATCH * 8):
            part = rows[i:i + embed.BATCH * 8]
            vecs = _embed([t for _i, t in part], "passage")
            with _write, _db() as conn:
                for (cid, _t), v in zip(part, vecs):
                    conn.execute("DELETE FROM chunk_vec WHERE chunk_id=?", (cid,))
                    conn.execute("INSERT INTO chunk_vec (chunk_id, collection, embedding) "
                                 "VALUES (?,?,?)", (cid, name, _blob(v)))
        with _write, _db() as conn:
            conn.execute("UPDATE collections SET embed_model=? WHERE name=?", (current, name))
        done[name] = len(rows)
        log(f"{name}: {len(rows)} chunk")
    return done


# -- import from rag-search ----------------------------------------------------------
def import_rows(rows, log=lambda *_: None) -> dict:
    """rag-search `/export` rows (JSONL: collection, document, chunk) → this
    store, RE-EMBEDDED: the dump's `embedding` is ignored (another model).
    Keeps the collection tier, the document fields (status, provenance,
    source, URL, hash, date) and each chunk's text, section, page and ordinal.
    Idempotent per (collection, name, version): a document already here is
    skipped. `{collection: {documents, chunks, skipped}}`."""
    tiers: dict[str, str] = {}
    docs: dict[tuple, dict] = {}
    chunks: dict[tuple, list] = {}
    current = None
    for row in rows:
        kind = row.get("type")
        if kind == "collection":
            current = str(row["name"])
            tiers[current] = str(row.get("tier") or "SEAL-0")
        elif kind == "document":
            if current is None:
                raise ValueError("dump: un documento prima della sua collection")
            docs[(current, row["id"])] = row
        elif kind == "chunk":
            if current is None:
                raise ValueError("dump: un chunk prima della sua collection")
            chunks.setdefault((current, row["document_id"]), []).append(row)
    out: dict[str, dict] = {c: {"documents": 0, "chunks": 0, "skipped": 0} for c in tiers}
    for col, tier in tiers.items():
        create_collection(col, tier)
    with _db() as conn:
        have = set(conn.execute("SELECT collection, name, version FROM documents").fetchall())
    for (col, did), d in docs.items():
        key = (col, str(d["name"]), str(d["version"]))
        if key in have:
            out[col]["skipped"] += 1
            continue
        items = sorted(chunks.get((col, did), []),
                       key=lambda c: (c.get("ordinal") is None, c.get("ordinal") or 0, c.get("id") or 0))
        items = [{"section": c.get("section"), "page": c.get("page"), "ordinal": c.get("ordinal"),
                  "text": chunking.clean_text(str(c.get("text") or ""))} for c in items]
        items = [c for c in items if c["text"].strip()]
        if not items:
            out[col]["skipped"] += 1
            continue
        _store(col, key[1], key[2], items, digest=d.get("hash") or "", url=d.get("source_url"),
               provenance=d.get("provenance") or "trusted", source=d.get("source"),
               tier=tier, supersede=False)
        with _write, _db() as conn:
            conn.execute("UPDATE documents SET status=?, ingested_at=coalesce(?, ingested_at) "
                         "WHERE collection=? AND name=? AND version=?",
                         (d.get("status") or "active", d.get("ingested_at"), *key))
        out[col]["documents"] += 1
        out[col]["chunks"] += len(items)
        log(f"{col}: {key[1]} {key[2]} ({len(items)} chunk)")
    return out
