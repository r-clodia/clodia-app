#!/usr/bin/env python3
"""No container path in the backends' code (clodia-platform#750, CI guard).

The desktop app keeps all data under `CLODIA_HOME` (`clodia_common.paths`).
A path of the old compose stack in non-test code is a default that would
silently point a native backend at a directory that does not exist, or at
someone else's: `/datadir`, `/gateway-state`, `/shared`, the `/clodia` bundle
mount, `/platform-src`, and the developer home `/Users/erreclaudea`.
Comments are ignored; API routes such as "/clodia/channels" are not paths.
Exit 1 with one line per hit.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCOPES = ("gateway/server", "orchestrator/server", "gateway/cli.py", "orchestrator/cli.py")
#: The one place that reads the old stack's paths on purpose: the migration
#: maps each container path of an export to the native layout (#758).
EXEMPT = ("gateway/server/migrate/",)
PATTERN = re.compile(
    r"""["'](?:/datadir(?:/[^"']*)?|/gateway-state(?:/[^"']*)?|/shared|/clodia|"""
    r"""/clodia/(?:secrets|docker|logs|boot|server)(?:/[^"']*)?|/platform-src(?:/[^"']*)?|"""
    r"""/Users/erreclaudea(?:/[^"']*)?)["']""")


def files(root: Path = ROOT):
    for scope in SCOPES:
        p = root / scope
        cands = [p] if p.is_file() else sorted(p.rglob("*.py"))
        for f in cands:
            if f.name.startswith("test_") or f.name.startswith("_test"):
                continue
            if f.relative_to(root).as_posix().startswith(EXEMPT):
                continue
            yield f


def hits(root: Path = ROOT) -> list[str]:
    out = []
    for f in files(root):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if PATTERN.search(code):
                out.append(f"{f.relative_to(root)}:{n}: {line.strip()}")
    return out


def main() -> int:
    found = hits()
    for h in found:
        print(h)
    if found:
        print(f"{len(found)} container path(s) in backend code: use clodia_common.paths (#750)",
              file=sys.stderr)
        return 1
    print("no container paths in backend code")
    return 0


if __name__ == "__main__":
    sys.exit(main())
