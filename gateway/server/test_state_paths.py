"""Stato decisionale del gateway (clodia-platform#80, #750).

Since #750 the decision state (whitelist, gate, delegations) lives in
`gateway/state/` under CLODIA_HOME — the gateway's own subtree — and never in
a directory the orchestrator writes. The container-era migration from the
shared datadir is gone with the containers.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import state_paths


class StateDirTests(unittest.TestCase):
    def test_the_state_is_under_gateway_state(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"CLODIA_HOME": home}):
                self.assertEqual(state_paths.state_dir(), Path(home) / "gateway" / "state")
                self.assertEqual(state_paths.shared_dir(), Path(home))
                self.assertTrue(state_paths.is_isolated())
                self.assertTrue(state_paths.configured())
                for name in state_paths.STATE_FILES:
                    p = state_paths.state_path(name)
                    self.assertTrue(str(p).startswith(str(Path(home) / "gateway" / "state")), f"{name} → {p}")

    def test_no_root_no_state(self) -> None:
        with patch.dict(os.environ, {"CLODIA_HOME": ""}):
            with self.assertRaises(RuntimeError):
                state_paths.state_dir()

    def test_no_container_variable_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
            with patch.dict(os.environ, {"CLODIA_HOME": home, "CLODIA_DATA": other,
                                         "CLODIA_TOOLS_STATE_DIR": other}):
                self.assertNotIn(other, str(state_paths.state_path("clodia-tools-gate.json")))


if __name__ == "__main__":
    unittest.main()
