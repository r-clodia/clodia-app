"""The embedding model: pinned, downloaded on first enable, verified.

`intfloat/multilingual-e5-small` (MIT), revision and both sha256 from
`versions.toml` (`[rag]`, clodia-platform#773). Files land in
`<data>/rag/models/multilingual-e5-small/<revision>/` through a `.partial`
directory renamed only once both hashes match.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
import tomllib
import urllib.request
from pathlib import Path

from clodia_common import paths as _paths

LOG = logging.getLogger("clodia-tools.rag.model")

NAME = "multilingual-e5-small"
DIM = 384
_HF = "https://huggingface.co/intfloat/multilingual-e5-small/resolve"
#: Published path on the hub → file name on disk, and the versions.toml key.
FILES = {"onnx/model.onnx": ("model.onnx", "model_sha256_onnx"),
         "tokenizer.json": ("tokenizer.json", "model_sha256_tokenizer")}

_state: dict = {"downloading": False, "error": None}
_lock = threading.Lock()


def _versions_file() -> Path:
    for root in (os.environ.get(_paths.BUNDLE_ENV), Path(__file__).resolve().parents[3]):
        if root and (Path(root) / "versions.toml").is_file():
            return Path(root) / "versions.toml"
    raise RuntimeError("versions.toml non trovato (né nel bundle né nel sorgente)")


def spec() -> dict:
    """`{revision, model_sha256_onnx, model_sha256_tokenizer}` from versions.toml."""
    with open(_versions_file(), "rb") as f:
        rag = tomllib.load(f).get("rag") or {}
    out = {"revision": rag.get("model_revision")}
    out.update({k: rag.get(k) for _p, (_n, k) in FILES.items()})
    if not all(out.values()):
        raise RuntimeError("versions.toml: [rag] incompleto")
    return out


def model_id() -> str:
    """What a collection's vectors were computed with (`collections.embed_model`)."""
    return f"{NAME}@{spec()['revision']}"


def model_dir() -> Path:
    override = os.environ.get("CLODIA_RAG_MODEL_DIR")
    if override:
        return Path(override)
    return _paths.rag() / "models" / NAME / spec()["revision"]


def ready() -> bool:
    d = model_dir()
    return all((d / name).is_file() for name, _k in FILES.values())


def state() -> str:
    """`ready` | `downloading` | `error` | `absent`."""
    if ready():
        return "ready"
    if _state["downloading"]:
        return "downloading"
    return "error" if _state["error"] else "absent"


def last_error() -> str | None:
    return _state["error"]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(base_url: str | None = None) -> Path:
    """Fetch both files at the pinned revision, verify, move into place.
    Idempotent: a model already in place is not fetched again."""
    s = spec()
    final = model_dir()
    if ready():
        return final
    partial = final.with_name(final.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    base = (base_url or os.environ.get("CLODIA_RAG_MODEL_BASE") or _HF).rstrip("/")
    try:
        for remote, (name, key) in FILES.items():
            url = f"{base}/{s['revision']}/{remote}"
            with urllib.request.urlopen(url, timeout=60) as resp, \
                    open(partial / name, "wb") as out:
                shutil.copyfileobj(resp, out, 1 << 20)
            got = _sha256(partial / name)
            if got != s[key]:
                raise RuntimeError(f"{name}: sha256 {got} ≠ atteso {s[key]}")
        if final.exists():
            shutil.rmtree(final)
        os.replace(partial, final)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    LOG.info("rag: modello %s pronto in %s", model_id(), final)
    return final


def start_download() -> bool:
    """In the background; False when one is already running or not needed."""
    with _lock:
        if _state["downloading"] or ready():
            return False
        _state.update(downloading=True, error=None)

    def run():
        try:
            download()
        except Exception as e:  # noqa: BLE001 — reported through state()
            LOG.warning("rag: download del modello fallito: %s", e)
            _state["error"] = str(e)[:300]
        finally:
            _state["downloading"] = False
    threading.Thread(target=run, name="rag-model-download", daemon=True).start()
    return True
