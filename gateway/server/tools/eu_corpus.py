"""eu_corpus — retrieval sulle collection RAG (corpus normativo UE, indici dei topic).

The public API of RAG in the gateway. Since clodia-platform#769 it serves the
built-in engine (`server/rag/local.py`: SQLite + sqlite-vec, embeddings in the
gateway) or, for the collections a remote is configured for, a rag-search
server reached only by the gateway (`server/rag/remote.py`). The router
(`server/rag/router.py`) picks one per collection; the shapes are rag-search's,
so every caller is unchanged. Returns citable passages (document + version + page).
"""
import time

from ..rag import router

DEFAULT_COLLECTION = "eu-normativa"


def _refuse_tombstoned(collection: str) -> None:
    """The single choke point (#671): every path of this client that writes a
    collection, and can therefore create it, refuses a name deleted on
    purpose — whoever calls it, provisioners and indexers included."""
    from .. import data_catalog
    data_catalog.refuse_tombstoned("rag", collection)


def ingest_text(collection: str, name: str, text: str, *, version: str = "1",
                source: str = "", provenance: str = "untrusted", tier: str | None = None,
                supersede: bool = True, url: str | None = None) -> dict:
    """Text as one document of `collection`, with its provenance (#600).
    `url` is stored as the document's source URL."""
    _refuse_tombstoned(collection)
    body = {"collection": collection, "name": name, "version": version, "text": text,
            "source": source, "provenance": provenance, "tier": tier,
            "supersede": bool(supersede)}
    if url:
        body["url"] = url
    return router.backend(collection).ingest_text(body)


def set_collection_tier(collection: str, tier: str) -> dict:
    """Set `collection`'s tier, creating it if needed: only the topic index
    uses it, to follow its topic's tier (#599)."""
    _refuse_tombstoned(collection)
    _tier_cache["at"] = 0.0
    return router.backend(collection).set_collection_tier(collection, tier)


def drop_collection(collection: str) -> dict:
    _tier_cache["at"] = 0.0
    return router.backend(collection).drop_collection(collection)


def search(query: str, k: int = 5, doc: str | None = None,
           collection: str = DEFAULT_COLLECTION) -> dict:
    """Cerca in una collection del corpus RAG (semantico, multilingue IT/EN).

    Returns {"query", "results": [{name, version, section, page, score, text}]}.
    Ogni risultato è una citazione: cita documento+versione+pagina e leggi il
    testo per intero prima di affermare una regola (retrieval ≠ verità).
    """
    return router.backend(collection).search(query, k, doc, collection)


def list_documents(collection: str = DEFAULT_COLLECTION) -> dict:
    """Elenca i documenti di una collection (nome, versione, status, n. chunk)."""
    return router.backend(collection).list_documents(collection)


def list_chunks(collection: str, name: str, version: str | None = None,
                limit: int = 50, offset: int = 0) -> dict:
    """The chunks of one document, in reading order (clodia-platform#671).
    LookupError when the document does not exist."""
    return router.backend(collection).list_chunks(collection, name, version, limit, offset)


def export_rows(collection: str):
    """Every row of `collection`, one dict at a time: {type: collection|document|
    chunk, ...}. The pre-delete export of clodia-platform#671 reads it."""
    yield from router.backend(collection).export_rows(collection)


def collections() -> dict:
    """Elenca le collection con tier e conteggi, ciascuna con il suo `backend`."""
    return router.collections()


def create_collection(collection: str, tier: str = "SEAL-1",
                      description: str | None = None) -> dict:
    """Crea una collection RAG. Una collection esistente tiene il suo tier:
    crearla non lo cambia."""
    _refuse_tombstoned(collection)
    _tier_cache["at"] = 0.0
    return router.backend(collection).create_collection(collection, tier)


_tier_cache: dict = {"at": 0.0, "map": {}}


def collection_tier(collection: str) -> str:
    """Tier (SEAL-N) di una collection, con cache 30s. Default SEAL-0 se ignota
    (fail-safe verso il tier più basso: l'ACL read/write resta comunque il gate)."""
    now = time.time()
    if now - _tier_cache["at"] > 30:
        try:
            m = {c["collection"]: c.get("tier", "SEAL-0")
                 for c in collections().get("collections", [])}
            _tier_cache.update(at=now, map=m)
        except Exception:  # noqa: BLE001 — su errore infra riusa la cache
            pass
    return _tier_cache["map"].get(collection, "SEAL-0")


def remove(doc_name: str, version: str | None = None,
           collection: str = DEFAULT_COLLECTION) -> dict:
    """Rimuove un documento da una collection (o una sua versione). Distruttivo."""
    return router.backend(collection).remove(doc_name, version, collection)


def ingest_bytes(content: bytes, filename: str, doc_name: str, version: str,
                 url: str | None = None, supersede: bool = False,
                 collection: str = DEFAULT_COLLECTION,
                 provenance: str = "untrusted") -> dict:
    """Un PDF (byte) nella collection.

    Chiamato server-side dal gateway dopo aver letto il file dal topic (i byte
    NON passano dal modello). Ritorna {status, collection, name, version, chunks}.
    """
    _refuse_tombstoned(collection)
    fields = {"name": doc_name, "version": version, "url": url, "collection": collection,
              "supersede": "true" if supersede else "false", "provenance": provenance}
    return router.backend(collection).ingest_bytes(content, filename, fields)
