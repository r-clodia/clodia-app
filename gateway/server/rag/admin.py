"""Settings of the RAG engine (clodia-platform#769): built-in on/off, remotes.

Admin only (`tools_api._authorized`). Writes `rag:` in the gateway config and
a remote's token in the vault (`rag_remote_<id>`, an infrastructure credential:
no agent grant). Nothing here returns a token.
"""
from __future__ import annotations

from . import model, router


def _rag_cfg() -> dict:
    from ..whitelist import CONFIG
    cfg = CONFIG.get("rag")
    if not isinstance(cfg, dict):
        cfg = CONFIG["rag"] = {}
    return cfg


def _save() -> None:
    from ..whitelist import save_config
    save_config()


def enable() -> dict:
    """Turn the built-in engine on and fetch the model in the background."""
    _rag_cfg()["builtin"] = True
    _save()
    model.start_download()
    return router.status(probe=False)


def disable() -> dict:
    _rag_cfg()["builtin"] = False
    _save()
    return router.status(probe=False)


def set_remote(body: dict) -> dict:
    """Add or replace a remote: `{id, url, collections: [...], token?}`. A
    token left out keeps the stored one; an empty string removes it."""
    rid = str(body.get("id") or "").strip()
    url = str(body.get("url") or "").strip().rstrip("/")
    cols = body.get("collections") or []
    if not router._ID.fullmatch(rid):
        raise ValueError("id: minuscole, cifre e '-', al massimo 32 caratteri")
    if not url.startswith(("http://", "https://")):
        raise ValueError("url: http:// o https://")
    if not isinstance(cols, list) or not all(isinstance(c, str) and c.strip() for c in cols):
        raise ValueError("collections: una lista di nomi")
    cols = sorted({c.strip() for c in cols})
    taken = {c: r["id"] for r in router.remotes() if r["id"] != rid for c in r["collections"]}
    clash = sorted(c for c in cols if c in taken)
    if clash:
        raise ValueError(f"già servite da un altro remoto: {', '.join(clash)}")
    cfg = _rag_cfg()
    others = [r for r in cfg.get("remotes") or [] if not (isinstance(r, dict) and r.get("id") == rid)]
    cfg["remotes"] = others + [{"id": rid, "url": url, "collections": cols}]
    if "token" in body:
        from .. import vault
        tok = str(body.get("token") or "")
        if tok:
            vault.deposit(router.token_credential(rid), {"token": tok}, grant_agents=[])
        else:
            vault.remove(router.token_credential(rid))
    _save()
    return router.status(probe=False)


def remove_remote(rid: str) -> dict:
    cfg = _rag_cfg()
    before = cfg.get("remotes") or []
    cfg["remotes"] = [r for r in before if not (isinstance(r, dict) and r.get("id") == rid)]
    if len(cfg["remotes"]) == len(before):
        raise LookupError(f"remoto '{rid}' non configurato")
    from .. import vault
    vault.remove(router.token_credential(rid))
    _save()
    return router.status(probe=False)
