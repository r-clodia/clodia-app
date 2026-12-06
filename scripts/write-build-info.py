#!/usr/bin/env python3
"""Write `build-info.json` at the repository root (clodia-platform#751).

`{version, commit, built_at, sdk_version}`: the app's VERSION, the commit it is
built from, when, and the pinned claude-agent-sdk. The orchestrator's `/health`
reads it through `CLODIA_BUILD_INFO`, which the desktop app sets. The installer
runs this after checking out the source; the bundle build (#762) will too.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build_info(root: Path = ROOT) -> dict:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "--short=7", "HEAD"],
                                capture_output=True, text=True, timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    sdk = "unknown"
    lock = root / "orchestrator" / "uv.lock"
    if lock.is_file():
        m = re.search(r'name = "claude-agent-sdk"\nversion = "([^"]+)"', lock.read_text(encoding="utf-8"))
        if m:
            sdk = m.group(1)
    return {"version": version, "commit": commit,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sdk_version": sdk}


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else ROOT / "build-info.json"
    out.write_text(json.dumps(build_info(), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
