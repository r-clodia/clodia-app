import os
from pathlib import Path
import yaml
from clodia_common import paths as _paths

# Layout repo (refactor v4): il pacchetto `server/` vive alla root del repo
# clodia-logic. `server/config.py` → parent = server/, parent.parent = repo root.
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent  # root del repo logic
# Backcompat: alcuni call site usavano TOOL_ROOT (la vecchia cartella
# tools/system/agent-server). Dopo l'appiattimento coincide con la root.
TOOL_ROOT = WORKSPACE_ROOT
# The instance data lives under the app's CLODIA_HOME (clodia-platform#750).
# `CLODIA_DATA` is kept as the name of that root for the callers that join
# below it; new code uses `data_path` or `clodia_common.paths`.
CLODIA_DATA = _paths.home()


def _load_config() -> dict:
    cfg_path = WORKSPACE_ROOT / "config.yaml"
    with open(cfg_path) as f:
        return yaml.safe_load(f)


CONFIG = _load_config()


def workspace_path(rel: str) -> Path:
    """Resolve a path relative to the Clodia bundle root (logic/tools)."""
    return WORKSPACE_ROOT / rel


def data_path(rel: str) -> Path:
    """Where a path relative to the old container datadir lives in the app's
    layout (#750): `agents` → `seeds/`, `spawns`, `plugins`, `packs`, `logs`,
    `secrets`/`pki` → `gateway/…`, anything else → `agents/` (the
    orchestrator's state). One map, shared with the gateway."""
    return _paths.legacy(rel)


HOST = os.environ.get("SERVER_HOST", CONFIG["server"]["host"])
# The desktop app picks a free loopback port and passes it (#749).
PORT = int(os.environ.get("CLODIA_ORCH_PORT") or CONFIG["server"]["port"])
LOG_LEVEL = CONFIG["server"]["log_level"]

DEFAULT_MODEL = CONFIG["sdk"]["default_model"]
SESSION_IDLE_TIMEOUT = CONFIG["sdk"]["session_idle_timeout_seconds"]

LOGS_DIR = WORKSPACE_ROOT / CONFIG["logging"]["dir"]
LOGS_DIR.mkdir(exist_ok=True)
