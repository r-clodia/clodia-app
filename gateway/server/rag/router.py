"""Which engine serves a collection (clodia-platform#769).

Gateway config, admin-only:

    rag:
      builtin: true            # the built-in engine (SQLite + sqlite-vec)
      remotes:
        - id: lab
          url: https://rag.example
          collections: [eu-normativa]

A collection listed under a remote is served ONLY by it; everything else is
local. The token of remote `<id>` is the vault entry `rag_remote_<id>`
`{token}`. Local and remote answer with the same shapes (rag-search's).
"""
from __future__ import annotations

import re

from . import embed, local, model
from .remote import Remote

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


class CollectionOnRemote(ValueError):
    """A local write to a collection a remote serves (HTTP 409)."""
    status = 409


def config() -> dict:
    from ..whitelist import CONFIG
    cfg = CONFIG.get("rag")
    return cfg if isinstance(cfg, dict) else {}


def builtin_enabled() -> bool:
    return bool(config().get("builtin"))


def remotes() -> list[dict]:
    out = []
    for r in config().get("remotes") or []:
        if not isinstance(r, dict) or not _ID.fullmatch(str(r.get("id") or "")):
            continue
        url = str(r.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        cols = [str(c) for c in r.get("collections") or [] if str(c).strip()]
        out.append({"id": r["id"], "url": url, "collections": cols})
    return out


def token_credential(rid: str) -> str:
    return f"rag_remote_{rid}"


def _token(rid: str) -> str:
    from .. import vault
    try:
        return str((vault.read_internal(token_credential(rid)) or {}).get("token") or "")
    except Exception:  # noqa: BLE001 — absent or unreadable: an anonymous remote
        return ""


def remote_for(collection: str) -> Remote | None:
    for r in remotes():
        if collection in r["collections"]:
            return Remote(r["id"], r["url"], _token(r["id"]))
    return None


def all_remotes() -> list[Remote]:
    return [Remote(r["id"], r["url"], _token(r["id"])) for r in remotes()]


def _local_ready() -> None:
    """The same `RuntimeError` a down rag-search gave: callers answer 502."""
    if not builtin_enabled():
        raise RuntimeError("eu-rag-search irraggiungibile (RAG integrato non attivo: "
                           "abilitalo dalle Impostazioni)")
    if not model.ready():
        raise RuntimeError(f"eu-rag-search irraggiungibile (RAG integrato: modello "
                           f"{model.state()})")


class Local:
    """The built-in engine with rag-search's response shapes."""
    id = "local"

    def _write_guard(self, collection: str) -> None:
        if remote_for(collection) is not None:
            raise CollectionOnRemote(
                f"la collection '{collection}' è servita da un server RAG remoto: "
                "non si crea né si scrive localmente")

    def _run(self, fn, *a, **kw):
        _local_ready()
        try:
            return fn(*a, **kw)
        except embed.ModelNotReady as e:
            raise RuntimeError(f"eu-rag-search irraggiungibile ({e})") from e

    def search(self, query, k=5, doc=None, collection=local.DEFAULT_COLLECTION) -> dict:
        return self._run(local.search, query, k, doc, collection)

    def list_documents(self, collection) -> dict:
        return {"collection": collection,
                "documents": self._run(local.list_documents, collection)}

    def list_chunks(self, collection, name, version=None, limit=50, offset=0) -> dict:
        return self._run(local.list_chunks, collection, name, version, limit, offset)

    def export_rows(self, collection):
        _local_ready()
        yield from local.export_collection(collection)

    def collections(self) -> dict:
        return {"collections": self._run(local.list_collections)}

    def create_collection(self, collection, tier) -> dict:
        self._write_guard(collection)
        return {"status": "ok", **self._run(local.create_collection, collection, tier)}

    def set_collection_tier(self, collection, tier) -> dict:
        self._write_guard(collection)
        return {"status": "ok", **self._run(local.set_collection_tier, collection, tier)}

    def drop_collection(self, collection) -> dict:
        return {"status": "ok", **self._run(local.drop_collection, collection)}

    def remove(self, doc_name, version=None, collection=local.DEFAULT_COLLECTION) -> dict:
        return {"status": "ok", **self._run(local.remove_document, doc_name, version, collection)}

    def ingest_text(self, body: dict) -> dict:
        self._write_guard(body["collection"])
        return {"status": "ok", **self._run(
            local.ingest_text, body["collection"], body["name"], body.get("version") or "1",
            text=body.get("text"), chunks=body.get("chunks"), source=body.get("source"),
            provenance=body.get("provenance") or "trusted", tier=body.get("tier"),
            supersede=bool(body.get("supersede")), url=body.get("url"))}

    def ingest_bytes(self, content: bytes, filename: str, fields: dict) -> dict:
        import os
        import tempfile
        self._write_guard(fields["collection"])
        fd, path = tempfile.mkstemp(suffix=".pdf")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(content)
            return {"status": "ok", **self._run(
                local.ingest_file, path, fields["name"], fields["version"],
                url=fields.get("url"), supersede=fields.get("supersede") == "true",
                collection=fields["collection"],
                provenance=fields.get("provenance") or "trusted")}
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass


LOCAL = Local()


def backend(collection: str):
    """The engine that serves `collection`."""
    return remote_for(collection) or LOCAL


def collections() -> dict:
    """Local rows plus each remote's LISTED rows, each tagged `backend`. A
    remote that does not answer is skipped, and named in `unavailable`."""
    rows: list[dict] = []
    unavailable: list[str] = []
    if builtin_enabled() and model.ready():
        listed = {c for r in remotes() for c in r["collections"]}
        rows += [{**r, "backend": "local"} for r in local.list_collections()
                 if r["collection"] not in listed]
    for r in all_remotes():
        mine = {c for x in remotes() if x["id"] == r.id for c in x["collections"]}
        try:
            got = r.collections().get("collections", [])
        except RuntimeError:
            unavailable.append(r.id)
            continue
        rows += [{**c, "backend": f"remote:{r.id}"} for c in got if c.get("collection") in mine]
    out = {"collections": sorted(rows, key=lambda c: c.get("collection") or "")}
    if unavailable:
        out["unavailable"] = unavailable
    return out


def status(probe: bool = True) -> dict:
    """`{builtin, model, remotes: [{id, url, collections, token, ok?}]}` — the
    token only as present/absent, never its value. `probe=False` makes no
    network call (`ok` is left out)."""
    rows = []
    for r in remotes():
        tok = _token(r["id"])
        row = {"id": r["id"], "url": r["url"], "collections": r["collections"],
               "token": "present" if tok else "absent"}
        if probe:
            row["ok"] = Remote(r["id"], r["url"], tok).health()
        rows.append(row)
    return {"builtin": builtin_enabled(), "model": model.state(),
            "model_error": model.last_error(), "model_id": _safe_model_id(),
            "remotes": rows}


def _safe_model_id() -> str | None:
    try:
        return model.model_id()
    except RuntimeError:
        return None
