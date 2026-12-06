"""The app's data layout (clodia-platform#750, ADR 0001 §8).

All data lives under one root, `CLODIA_HOME`, which the desktop app sets.
On macOS the root is `~/Library/Application Support/Clodia`, on Windows
`%LOCALAPPDATA%\\Clodia`, and in tests a temporary directory. Each subtree
has one writer (docs/data-ownership.md). Without `CLODIA_HOME` every
accessor raises: there is no container default to fall back on.

`legacy(rel)` maps a path relative to the old container datadir
(`/datadir/<rel>`) to its place in this layout. It is the one table both
backends share, so a file the orchestrator writes under one old name is the
file the gateway reads under the same name. The migration of an existing
instance (#758) copies `/datadir/<x>` to `legacy(x)`.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path, PurePosixPath

HOME_ENV = "CLODIA_HOME"
BUNDLE_ENV = "CLODIA_BUNDLE_ROOT"

DIR_MODE = 0o700
FILE_MODE = 0o600


def home() -> Path:
    raw = (os.environ.get(HOME_ENV) or "").strip()
    if not raw:
        raise RuntimeError("CLODIA_HOME not set")
    return Path(raw)


def bundle_root() -> Path:
    """Read-only code and resources (the app bundle, or the source checkout)."""
    raw = (os.environ.get(BUNDLE_ENV) or "").strip()
    if not raw:
        raise RuntimeError("CLODIA_BUNDLE_ROOT not set")
    return Path(raw)


# -- the gateway's subtree ---------------------------------------------------
def gateway_root() -> Path:
    return home() / "gateway"


def gateway_vault() -> Path:
    return gateway_root() / "vault"


def topics_store() -> Path:
    return gateway_root() / "topics-store"


def gateway_state() -> Path:
    return gateway_root() / "state"


def gateway_secrets() -> Path:
    return gateway_root() / "secrets"


def pki_public() -> Path:
    return gateway_root() / "pki"


def rag() -> Path:
    return home() / "rag"


# -- packs ---------------------------------------------------------------------
def plugins() -> Path:
    return home() / "plugins"


def packs() -> Path:
    return home() / "packs"


def packs_runtime() -> Path:
    """`runtime/{venv,npm}` of today, until each pack gets its own (#753)."""
    return packs() / "_runtime"


# -- the orchestrator's subtree, seeds, spawns -------------------------------
def orch_state() -> Path:
    return home() / "agents"


def seeds() -> Path:
    return home() / "seeds"


def spawns() -> Path:
    return home() / "spawns"


def transfers() -> Path:
    return home() / "transfers"


def logs() -> Path:
    return home() / "logs"


def run() -> Path:
    return home() / "run"


def cache() -> Path:
    return home() / "cache"


def egress_spool() -> Path:
    return home() / "egress" / "spool"


def app_config() -> Path:
    return home() / "app.toml"


def db_snapshots() -> Path:
    return home() / ".db-snapshots"


def local_shared() -> Path:
    """The person's shared folder: `local_shared_dir` in the gateway's
    settings, else `~/ClodiaShared`. Outside CLODIA_HOME on purpose."""
    try:
        import json
        settings = json.loads((gateway_state() / "settings.json").read_text(encoding="utf-8"))
        raw = str(settings.get("local_shared_dir") or "").strip()
        if raw and os.path.isabs(raw):
            return Path(raw)
    except (OSError, ValueError, RuntimeError):
        pass
    return Path.home() / "ClodiaShared"


# -- the old container datadir, mapped -----------------------------------------
#: First segment of a `/datadir/<rel>` path → its new parent. Anything not
#: listed is orchestrator state (`agents/<rel>`).
_LEGACY_DIRS = {
    "agents": seeds,
    "spawns": spawns,
    "plugins": plugins,
    "packs": packs,
    "runtime": packs_runtime,
    "logs": logs,
    "secrets": gateway_secrets,
    "pki": pki_public,
    "clodia-vault": gateway_vault,
    ".db-snapshots": db_snapshots,
    # The Linux uid sandbox of MCP backends (container era, replaced in phase 2):
    # its uids traverse to their homes, which `gateway/` (0700) would forbid.
    "mcp-sandbox": lambda: home() / "mcp-sandbox",
}
#: Gateway-owned directories of the old datadir: they move under `gateway/`.
_LEGACY_GATEWAY = frozenset({"datastores", "deleted", "migrations", "services",
                             "audit", "backups", "components"})
#: Single files of the old datadir that are gateway state.
_LEGACY_GATEWAY_STATE = frozenset({"human-mcp-grants.json", "proxy-assertions.json",
                                   "profile.yaml", "eu-rag-ingest-token"})


def legacy(rel: str = "") -> Path:
    """Where `/datadir/<rel>` lives now. `legacy("")` is the root itself."""
    parts = [p for p in PurePosixPath(str(rel).replace("\\", "/")).parts if p not in ("", "/", ".")]
    if ".." in parts:
        raise ValueError(f"legacy path escapes the datadir: {rel!r}")
    if not parts:
        return home()
    head, rest = parts[0], parts[1:]
    if head == "clodia-vault" and rest[:1] == ["topics-store"]:
        return topics_store().joinpath(*rest[1:])
    if head in _LEGACY_DIRS:
        return _LEGACY_DIRS[head]().joinpath(*rest)
    if head in _LEGACY_GATEWAY:
        return gateway_root().joinpath(head, *rest)
    if head in _LEGACY_GATEWAY_STATE and not rest:
        return gateway_state() / head
    return orch_state().joinpath(*parts)


def make_private(d: Path) -> Path:
    """Create `d` and every missing parent at 0700. `mkdir(parents=True,
    mode=…)` applies the mode to the last directory only: a `gateway/`
    created on the way would be 0755, and the self-check refuses that."""
    missing = []
    p = Path(d)
    while not p.exists():
        missing.append(p)
        if p.parent == p:
            break
        p = p.parent
    for m in reversed(missing):
        try:
            m.mkdir(mode=DIR_MODE)
        except FileExistsError:
            continue
        os.chmod(m, DIR_MODE)
    return Path(d)


# -- layout and self-check ---------------------------------------------------
_LAYOUT = (gateway_root, gateway_vault, topics_store, gateway_state, gateway_secrets, pki_public,
           plugins, packs, orch_state, seeds, spawns, transfers, logs, rag, run, cache)


def ensure_layout() -> list[Path]:
    """Create every directory of the layout at 0700 (existing ones keep
    their mode). New files under CLODIA_HOME are created 0600 by the
    process umask, which this sets to 077. Returns what it created."""
    os.umask(0o077)
    created = []
    root = home()
    if not root.exists():
        root.mkdir(parents=True, mode=DIR_MODE)
        created.append(root)
    for accessor in _LAYOUT:
        d = accessor()
        if not d.exists():
            d.mkdir(parents=True, mode=DIR_MODE)
            created.append(d)
    # ~/ClodiaShared is the person's folder, outside CLODIA_HOME: the gateway
    # creates it when it serves it, not this layout.
    return created


def selfcheck(role: str) -> None:
    """Refuse to run on a layout another user could read (SystemExit).

    `CLODIA_HOME` must not be a symlink, and `gateway/` must belong to this
    user with mode 0700. `role` names the caller in the message."""
    root = home()
    if root.is_symlink():
        raise SystemExit(f"{role}: CLODIA_HOME {root} is a symlink; refusing to start")
    g = gateway_root()
    try:
        st = g.stat()
    except FileNotFoundError:
        raise SystemExit(f"{role}: {g} does not exist; run ensure_layout first")
    if hasattr(os, "geteuid") and st.st_uid != os.geteuid():
        raise SystemExit(f"{role}: {g} belongs to uid {st.st_uid}, not to this user")
    if os.name != "nt" and stat.S_IMODE(st.st_mode) != DIR_MODE:
        raise SystemExit(f"{role}: {g} has mode {oct(stat.S_IMODE(st.st_mode))}, "
                         f"expected 0o700; refusing to start")


#: Exit code of a refused start: fatal configuration, the app does not
#: restart it and shows the error (#749, EX_CONFIG).
EXIT_CONFIG = 78


def boot(role: str) -> Path:
    """At a backend's start: create the layout, run the self-check, and
    exit with EXIT_CONFIG and the reason when either fails."""
    import sys
    try:
        ensure_layout()
        selfcheck(role)
        if role == "gateway":
            # The person's shared folder (#750), served by the gateway.
            local_shared().mkdir(parents=True, exist_ok=True)
        return home()
    except RuntimeError as e:
        print(f"{role}: refusing to start: {e} (the desktop app sets it, #750)", file=sys.stderr)
    except SystemExit as e:
        print(str(e.code), file=sys.stderr)
    except OSError as e:
        print(f"{role}: refusing to start: the data layout cannot be created: {e}", file=sys.stderr)
    raise SystemExit(EXIT_CONFIG)
