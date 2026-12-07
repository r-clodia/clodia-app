"""`migrate import`: a compose export into the native data directory (#758).

Run with the app closed. Refuses a data directory that already holds data
(only `app.toml`, `logs/`, `run/` may be there), unless `topics_only`.
Files are written 0600 in 0700 directories, owned by the person running it.
The source bundle is only read.

Not done here, and said in the report:
- the vault and the secrets stay plaintext files, as they were in the volumes,
  until the encrypted vault of #772 imports them;
- the gateway rebuilds each pack's environment at its first start (#753)
  unless `pack_envs` asks for it now.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from clodia_common import paths

from . import mapping
from .bundle import BundleError, open_bundle

#: What a fresh install leaves in the data directory before any data.
FRESH = frozenset({"app.toml", "logs", "run", ".DS_Store"})
#: Container host names a migrated config may still point at.
_CONTAINER_HOSTS = re.compile(
    r"https?://(agent-server|clodia-tools|drawio-mcp|rag-search|rag-pg|whatsapp|webui|"
    r"egress-proxy|ingress|host\.docker\.internal)\b[^\s'\"]*")


class ImportRefused(RuntimeError):
    pass


def _fresh(home: Path) -> bool:
    return not home.exists() or all(p.name in FRESH for p in home.iterdir())


def _write(dest: Path, src, mtime: float) -> None:
    paths.make_private(dest.parent)
    tmp = dest.with_name(dest.name + ".migrate-tmp")
    with open(tmp, "wb") as out:
        shutil.copyfileobj(src, out, 1 << 20)
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)
    os.utime(dest, (mtime, mtime))


def _topic_key(full: str) -> str | None:
    """`tier/name` of a path inside the topics store, None elsewhere."""
    prefix = "/datadir/clodia-vault/topics-store/"
    if not full.startswith(prefix):
        return None
    bits = full[len(prefix):].split("/")
    if len(bits) < 3 or bits[0].startswith("_"):
        return None
    return f"{bits[0]}/{bits[1]}"


def _existing_topics() -> set[str]:
    root = paths.topics_store()
    return {f"{m.parent.parent.name}/{m.parent.name}" for m in root.glob("*/*/meta.json")} \
        if root.is_dir() else set()


def run(bundle_path: str, *, topics_only: bool = False, rag: bool = True,
        pack_envs: bool = False, log=lambda *_: None) -> dict:
    home = paths.home()
    if not topics_only and not _fresh(home):
        extra = sorted(p.name for p in home.iterdir() if p.name not in FRESH)
        raise ImportRefused(f"la cartella dati {home} contiene già dati ({', '.join(extra[:6])}): "
                            "l'import completo va in un'installazione vuota (o --topics-only)")
    report: dict = {"bundle": str(bundle_path), "home": str(home), "topics_only": topics_only,
                    "parts": [], "excluded": {}, "topics_imported": [], "topics_skipped": [],
                    "warnings": [], "rag": None, "pack_envs": None}
    with open_bundle(bundle_path) as b:
        log("verifica del bundle (sha256, conteggi)…")
        b.check()
        report["source"] = {"host": b.manifest.get("host"),
                            "exported_at": b.manifest.get("exported_at")}
        targets = [p["target"] for p in b.parts]
        have_topics = _existing_topics() if topics_only else set()
        for part in b.parts:
            copied = skipped = 0
            log(f"{part['target']}: {part['files']} file…")
            for rel, info, src in b.iter_files(part):
                full = part["target"].rstrip("/") + ("/" + rel if rel else "")
                if mapping.owner_part(full, targets) != part["target"]:
                    skipped += 1            # shadowed by a nested mount
                    continue
                if topics_only:
                    key = _topic_key(full)
                    if key is None or key in have_topics or "/minutes/" in full:
                        skipped += 1
                        continue
                why = mapping.why_excluded(full)
                if why:
                    report["excluded"][why] = report["excluded"].get(why, 0) + 1
                    continue
                dest = mapping.destination(full)
                if dest is None:
                    skipped += 1
                    continue
                if full.startswith(mapping.SHARED_LOCAL) and dest.exists():
                    skipped += 1            # ~/ClodiaShared: never overwrite the person's files
                    continue
                _write(dest, src, info.mtime)
                copied += 1
                if topics_only and full.endswith("/meta.json") and _topic_key(full):
                    report["topics_imported"].append(_topic_key(full))
            report["parts"].append({"target": part["target"], "copied": copied,
                                    "skipped": skipped})
        if topics_only:
            report["topics_skipped"] = sorted(
                t for t in b.survey().get("topics") or [] if t in have_topics)
        if not topics_only:
            report["warnings"] += _config_warnings()
            report["warnings"].append(
                "vault e segreti sono file in chiaro (0600), come nei volumi: li cifra "
                "l'import del vault cifrato (#772)")
            if rag and b.manifest.get("rag"):
                report["rag"] = _import_rag(b, log)
    if pack_envs and not topics_only:
        from ..tools import pack_runtime
        report["pack_envs"] = pack_runtime.reconcile()
    return report


def _config_warnings() -> list[str]:
    """Container host names left in the gateway config: the backends that
    pointed at a container of the stack do not exist natively."""
    out = []
    for f in sorted(paths.gateway_state().glob("*.yaml")):
        if ".bak" in f.name:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        for m in sorted(set(_CONTAINER_HOSTS.findall(text))):
            out.append(f"{f.name}: punta ancora al container «{m}» dello stack "
                       "(backend da smontare o aggiornare dopo il primo avvio)")
    return out


def _enable_builtin_rag() -> None:
    """`rag.builtin: true` in the migrated gateway config, written directly:
    the gateway is not running during an import."""
    import yaml
    cfg_path = paths.gateway_state() / "clodia-tools-config.yaml"
    cfg = {}
    if cfg_path.is_file():
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    rag = cfg.get("rag") if isinstance(cfg.get("rag"), dict) else {}
    rag["builtin"] = True
    cfg["rag"] = rag
    paths.make_private(cfg_path.parent)
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.chmod(cfg_path, 0o600)


def _import_rag(b, log) -> dict:
    from ..rag import local, model
    _enable_builtin_rag()
    if not model.ready():
        log("RAG: scarico il modello e5-small (≈ 490 MB)…")
        model.download()
    log("RAG: re-embedding delle collection…")
    return local.import_rows(b.rag_rows(), log=log)


def refuse_reason(exc: Exception) -> str:
    if isinstance(exc, (ImportRefused, BundleError)):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"
