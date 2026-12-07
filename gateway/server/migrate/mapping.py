"""Where a container path lands in the native data directory (#758, #750).

`/datadir/<rel>` goes through `paths.legacy()` (the #750 ownership table),
`/gateway-state/<x>` to `gateway/state/<x>`, `/shared/<x>` to `transfers/<x>`,
the Mac folder bound at `…/topics-store/_shared-local` to `~/ClodiaShared`.
What is not copied returns None, with the reason in `why_excluded`.
"""
from __future__ import annotations

from pathlib import Path

from clodia_common import paths

SHARED_LOCAL = "/datadir/clodia-vault/topics-store/_shared-local"
#: First segments of /datadir that are not data any more: the shared pack
#: runtime (rebuilt per pack, #753), the uid sandbox homes (phase 2), pack
#: services (removed, #753), container DB snapshots.
EXCLUDED_DATADIR = frozenset({"runtime", "mcp-sandbox", "services", ".db-snapshots"})
#: Files the import itself edits after copying (`rag.builtin`): verify checks
#: they exist, not their size.
REWRITTEN = frozenset({"/gateway-state/clodia-tools-config.yaml"})
#: Gateway state files of the container era only.
EXCLUDED_STATE = frozenset({"eu-rag-ingest-token"})


def why_excluded(full: str) -> str | None:
    parts = full.strip("/").split("/")
    if parts[0] == "datadir" and len(parts) > 1:
        if parts[1] in EXCLUDED_DATADIR:
            return f"/datadir/{parts[1]} non migra"
        if parts[1] == "spawns" and len(parts) > 3:
            return "scratch degli spawn"
        if parts[1] == "spawns" and len(parts) == 3 and parts[2] != "spawn-seq.json":
            return "scratch degli spawn"
    if parts[0] == "gateway-state" and len(parts) == 2 and parts[1] in EXCLUDED_STATE:
        return "stato del vecchio rag-search"
    if parts[0] == "shared" and len(parts) > 1 and parts[1] == "exchanges" \
            and parts[-1].endswith(".clx"):
        return "envelope di transfer scaduti"
    return None


def destination(full: str) -> Path | None:
    """The native path of container path `full`, or None when not copied."""
    if why_excluded(full):
        return None
    if full == SHARED_LOCAL or full.startswith(SHARED_LOCAL + "/"):
        return paths.local_shared().joinpath(*full[len(SHARED_LOCAL):].strip("/").split("/")) \
            if full != SHARED_LOCAL else paths.local_shared()
    parts = full.strip("/").split("/")
    head, rest = parts[0], parts[1:]
    if head == "datadir":
        return paths.legacy("/".join(rest))
    if head == "gateway-state":
        return paths.gateway_state().joinpath(*rest)
    if head == "shared":
        return paths.transfers().joinpath(*rest)
    return None


def owner_part(full: str, targets: list[str]) -> str:
    """The deepest mount that covers `full`: a nested volume shadows what its
    parent volume holds at the same path, as in the container."""
    best = ""
    for t in targets:
        if (full == t or full.startswith(t.rstrip("/") + "/")) and len(t) > len(best):
            best = t
    return best
