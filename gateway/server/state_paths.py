"""Percorsi dello STATO DECISIONALE del gateway (issue clodia-platform#80, #750).

Whitelist per-agente, consensi del gate e deleghe **sono** le decisioni di
autorizzazione del reference monitor. Se un processo che il gateway deve
confinare può riscriverli, il confine cade dall'interno.

Since #750 they live in `gateway/state/` under `CLODIA_HOME`, the gateway's
own subtree (0700, `clodia_common.paths`). The container layout — a shared
`CLODIA_DATA` and a gateway-only `CLODIA_TOOLS_STATE_DIR`, with a one-time
migration between the two — is gone: an existing instance is moved by #758.
"""
from __future__ import annotations

import logging
from pathlib import Path

from clodia_common import paths as _paths

LOG = logging.getLogger("clodia-tools.state")

#: Nomi (relativi alla state dir) dei file di stato decisionale del gateway.
#: Chi aggiunge stato decisionale nuovo lo aggiunge qui.
STATE_FILES = (
    "clodia-tools-config.yaml",
    "clodia-tools-gate.json",
    "clodia-tools-gate-revoked.json",
    "clodia-tools-gate-requests.json",
    "delegations/active.jsonl",
)


def shared_dir() -> Path:
    """The app's data root (`CLODIA_HOME`), which the orchestrator shares."""
    return _paths.home()


def state_dir() -> Path:
    """Directory dello stato decisionale: `gateway/state/`, created (0700)
    when missing so that every writer finds it."""
    d = _paths.gateway_state()
    if not d.is_dir():
        _paths.make_private(d)
    return d


def configured() -> bool:
    """Always true natively: the layout is configured by CLODIA_HOME."""
    return True


def is_isolated() -> bool:
    """True: the state is in the gateway's own subtree, never in a directory
    shared with the orchestrator."""
    return True


def state_path(name: str) -> Path:
    """Percorso del file di stato `name`."""
    return state_dir() / name
