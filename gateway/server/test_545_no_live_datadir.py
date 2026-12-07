"""clodia-platform#545 §6, #750 — a test run must not be able to reach the live data.

On 2026-10-14 a suite run inside an agent's scratch moved three of the
gateway's own state files out of the colony's `/datadir` (clodia-platform#541):
a variable that named the live data directory was inherited by the tests.

Since #750 the live data is the app's `CLODIA_HOME`, and no code falls back
to a container path when it is missing: every accessor raises. The harness
(`scripts/run_suite.py`, behind `make test` and CI) points CLODIA_HOME at a
throw-away directory, unconditionally, so an inherited value never reaches a
test.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent

#: What used to be a live default and must not come back.
CONTAINER_PATHS = ("/datadir", "/gateway-state")


class HarnessIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(_REPO.parent / "scripts"))
        try:
            import run_suite  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        live = str(Path.home() / "Library" / "Application Support" / "Clodia")
        cls.inherited = {"CLODIA_HOME": live, "CLODIA_BUNDLE_ROOT": "/Applications/Clodia.app"}
        cls.env = run_suite.test_env(cls.inherited)
        cls.live = live

    def test_the_harness_replaces_an_inherited_clodia_home(self) -> None:
        home = self.env.get("CLODIA_HOME")
        self.assertIsNotNone(home, "CLODIA_HOME is not set by run_suite.test_env")
        self.assertNotEqual(home, self.live, "the override must be unconditional (#541)")
        self.assertIn("clodia-suite-", home)


class NoContainerDefaultTests(unittest.TestCase):
    def test_no_gateway_code_falls_back_to_a_container_path(self) -> None:
        """The CI guard of #750 in this suite: a default under `/datadir`
        written tomorrow arrives here red instead of reaching a native app."""
        pattern = re.compile(r'["\'](%s)(/[^"\']*)?["\']' % "|".join(re.escape(p) for p in CONTAINER_PATHS))
        found = []
        for src in sorted((_REPO / "server").rglob("*.py")):
            if src.name.startswith("test_") or src.name.startswith("_test"):
                continue
            if src.relative_to(_REPO).as_posix().startswith("server/migrate/"):
                continue            # maps the old stack's paths on purpose (#758)
            for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("#", 1)[0]
                if pattern.search(code):
                    found.append(f"{src.relative_to(_REPO)}:{n}: {line.strip()}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
