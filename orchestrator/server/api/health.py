"""`GET /health`: liveness plus what is running (clodia-platform#751).

The version and commit come from `build-info.json`, which the build writes
(`scripts/write-build-info.py`) and the app names in `CLODIA_BUILD_INFO`. It is
read once, at import: no `git` subprocess on the event loop, and an installed
app has no repository to ask anyway. Without the file every field is "dev".
"""
import json
import os
from datetime import datetime, timezone

from fastapi import APIRouter

from .. import __version__

router = APIRouter()

BUILD_INFO_ENV = "CLODIA_BUILD_INFO"


def load_build_info(path: str | None = None) -> dict:
    """`{version, commit, built_at, sdk_version}`; "dev" for what is missing."""
    info = {"version": "dev", "commit": "dev", "built_at": "dev", "sdk_version": "dev"}
    p = path if path is not None else (os.environ.get(BUILD_INFO_ENV) or "").strip()
    if p:
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            for k in info:
                if isinstance(data.get(k), str) and data[k].strip():
                    info[k] = data[k].strip()
        except (OSError, ValueError):
            pass
    return info


_BUILD = load_build_info()


@router.get("/health")
async def health():
    return {
        "status": "ok",
        # The orchestrator's own semver, kept for the title tooltip.
        "version": __version__,
        # What the Sidebar shows: the app's release.
        "platform": f"v{_BUILD['version']}" if _BUILD["version"] != "dev" else "dev",
        "commit": _BUILD["commit"],
        "built_at": _BUILD["built_at"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
