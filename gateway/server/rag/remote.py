"""A remote rag-search server, reached only by the gateway (clodia-platform#769).

The HTTP client `eu_corpus` was until #769, parameterised by `(base_url,
token)`. The token comes from the vault (`rag_remote_<id>`) and is sent as a
bearer header only: it is never part of a URL, an error or a log line.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid

_TIMEOUT = float(os.environ.get("EU_RAG_SEARCH_TIMEOUT", "15"))
# L'ingest può essere lento (estrazione+embedding di un PDF grande).
_INGEST_TIMEOUT = float(os.environ.get("EU_RAG_INGEST_TIMEOUT", "300"))


class Remote:
    def __init__(self, rid: str, base_url: str, token: str = "") -> None:
        self.id = rid
        self.base = base_url.rstrip("/")
        self._token = token

    def __repr__(self) -> str:          # never the token
        return f"Remote({self.id!r}, {self.base!r})"

    def _headers(self, extra: dict | None = None) -> dict:
        h = dict(extra or {})
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        return h

    def _down(self, what: str, e: Exception) -> RuntimeError:
        return RuntimeError(f"eu-rag-search irraggiungibile ({self.id}: {self.base}) "
                            f"{what}: {getattr(e, 'reason', type(e).__name__)}")

    def _get(self, path: str, params: dict) -> dict:
        url = f"{self.base}{path}?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 404 and path == "/chunks":
                raise LookupError(f"documento '{params.get('name')}' non presente in "
                                  f"'{params.get('collection')}'") from e
            raise RuntimeError(f"eu-rag-search {path} HTTP {e.code}: "
                               f"{e.read().decode('utf-8', 'ignore')[:200]}") from e
        except urllib.error.URLError as e:
            raise self._down(path, e) from e

    def _post(self, path: str, data: bytes, content_type: str, timeout: float) -> dict:
        req = urllib.request.Request(f"{self.base}{path}", data=data, method="POST",
                                     headers=self._headers({"Content-Type": content_type}))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"eu-rag {path} HTTP {e.code}: "
                               f"{e.read().decode('utf-8', 'ignore')[:200]}") from e
        except urllib.error.URLError as e:
            raise self._down(path, e) from e

    def _post_json(self, path: str, body: dict, timeout: float | None = None) -> dict:
        return self._post(path, json.dumps(body).encode(), "application/json",
                          timeout or _INGEST_TIMEOUT)

    # -- the rag-search API ------------------------------------------------------
    def search(self, query, k=5, doc=None, collection="eu-normativa") -> dict:
        params = {"q": query, "k": max(1, min(int(k), 20)), "collection": collection}
        if doc:
            params["doc"] = doc
        return self._get("/search", params)

    def list_documents(self, collection) -> dict:
        return self._get("/documents", {"collection": collection})

    def list_chunks(self, collection, name, version=None, limit=50, offset=0) -> dict:
        params = {"collection": collection, "name": name, "limit": int(limit),
                  "offset": int(offset)}
        if version:
            params["version"] = version
        return self._get("/chunks", params)

    def export_rows(self, collection):
        url = f"{self.base}/export?" + urllib.parse.urlencode({"collection": collection})
        req = urllib.request.Request(url, headers=self._headers())
        try:
            resp = urllib.request.urlopen(req, timeout=_INGEST_TIMEOUT)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"eu-rag export HTTP {e.code}: "
                               f"{e.read().decode('utf-8', 'ignore')[:200]}") from e
        except urllib.error.URLError as e:
            raise self._down("/export", e) from e
        with resp:
            for line in resp:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def collections(self) -> dict:
        return self._get("/collections", {})

    def create_collection(self, collection, tier) -> dict:
        return self._post_json("/collections", {"collection": collection, "tier": tier}, _TIMEOUT)

    def set_collection_tier(self, collection, tier) -> dict:
        return self._post_json("/collections/tier", {"collection": collection, "tier": tier},
                               _TIMEOUT)

    def drop_collection(self, collection) -> dict:
        return self._post_json("/collections/drop", {"collection": collection}, _TIMEOUT)

    def remove(self, doc_name, version=None, collection="eu-normativa") -> dict:
        fields = {"name": doc_name, "collection": collection}
        if version:
            fields["version"] = version
        return self._post("/remove", urllib.parse.urlencode(fields).encode(),
                          "application/x-www-form-urlencoded", _TIMEOUT)

    def ingest_text(self, body: dict) -> dict:
        return self._post_json("/ingest_text", body)

    def ingest_bytes(self, content: bytes, filename: str, fields: dict) -> dict:
        body, boundary = _multipart(fields, "file", filename, content)
        return self._post("/ingest", body, f"multipart/form-data; boundary={boundary}",
                          _INGEST_TIMEOUT)

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    f"{self.base}/health", headers=self._headers()), timeout=5) as resp:
                return resp.status == 200
        except Exception:  # noqa: BLE001 — a status, not an error
            return False


def _multipart(fields: dict, file_field: str, filename: str, content: bytes) -> tuple[bytes, str]:
    """Costruisce un body multipart/form-data (solo stdlib)."""
    boundary = "----eucorpus" + uuid.uuid4().hex
    crlf = b"\r\n"
    buf = []
    for k, v in fields.items():
        if v is None:
            continue
        buf.append(b"--" + boundary.encode())
        buf.append(f'Content-Disposition: form-data; name="{k}"'.encode())
        buf.append(b"")
        buf.append(str(v).encode())
    buf.append(b"--" + boundary.encode())
    buf.append(f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"'.encode())
    buf.append(b"Content-Type: application/pdf")
    buf.append(b"")
    buf.append(content)
    buf.append(b"--" + boundary.encode() + b"--")
    buf.append(b"")
    return crlf.join(buf), boundary
