"""clodia-platform#751 — every internal call goes through `gateway_internal`.

The gateway serves `/internal/*` only on its unix socket in the desktop app.
A module that builds an internal URL from `CLODIA_TOOLS_MCP_URL` and calls it
with `requests`/`httpx` directly would hit the public TCP port (404) — or, in
a gateway without the split, a port a spawn can reach. This guard fails on
both shapes.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED_ENV_READERS = {"api/gateway_internal.py", "sdk_runtime/session.py"}
DIRECT = re.compile(r"\b(requests|httpx|_httpx)\.(get|post|put|delete|patch|request)\(")


def _sources():
    for f in sorted(ROOT.rglob("*.py")):
        if f.name.startswith("test_"):
            continue
        yield f.relative_to(ROOT).as_posix(), f.read_text(encoding="utf-8")


class NoInternalOverTcpTests(unittest.TestCase):
    def test_only_the_helper_derives_the_gateway_from_the_mcp_url(self):
        readers = sorted(rel for rel, src in _sources()
                         if re.search(r'environ\.get\(\s*"CLODIA_TOOLS_MCP_URL"', src)
                         or re.search(r'environ\[\s*"CLODIA_TOOLS_MCP_URL"', src))
        self.assertEqual([r for r in readers if r not in ALLOWED_ENV_READERS], [])

    def test_no_direct_http_call_to_an_internal_route(self):
        hits = []
        for rel, src in _sources():
            if rel == "api/gateway_internal.py":
                continue
            for n, line in enumerate(src.splitlines(), 1):
                code = line.split("#", 1)[0]
                if DIRECT.search(code) and "/internal" in code:
                    hits.append(f"{rel}:{n}: {line.strip()}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
