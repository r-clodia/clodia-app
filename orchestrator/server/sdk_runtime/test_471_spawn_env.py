"""clodia-platform#471, #770 — no runtime's spawn inherits the orchestrator-only
secrets or the provider keys of the orchestrator's environment. Since #770 the
three runtimes build it by allowlist with `child_env.spawn_env`."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from . import session


SENSITIVE = {"CLODIA_ORCHESTRATOR_SECRET": "orch", "GIT_TOKEN": "ghp_x",
             "ANTHROPIC_API_KEY": "sk-ant-x", "OPENAI_API_KEY": "sk-x"}


class SpawnEnvFromTheProcessEnvTests(unittest.TestCase):
    def test_orchestrator_secrets_and_provider_keys_are_dropped(self) -> None:
        with patch.dict(os.environ, {**SENSITIVE, "PATH": "/usr/bin", "HOME": "/Users/person"}):
            env = session.spawn_env(os.environ, "clodia-1", home="/tmp/spawn")
        for k in SENSITIVE:
            self.assertNotIn(k, env)
        self.assertEqual("/usr/bin", env["PATH"])
        self.assertEqual("/tmp/spawn", env["HOME"])

    def test_the_process_env_itself_is_not_touched(self) -> None:
        with patch.dict(os.environ, SENSITIVE):
            session.spawn_env(os.environ, "clodia-1", home="/tmp/spawn")
            self.assertEqual("orch", os.environ["CLODIA_ORCHESTRATOR_SECRET"])

    def test_the_three_runtimes_build_their_env_from_it(self) -> None:
        src = open(session.__file__, encoding="utf-8").read()
        self.assertIn("child_env = spawn_env(os.environ,", src)                 # claude
        self.assertIn("env = spawn_env(os.environ, _execution_id(self._spawn)", src)  # codex
        self.assertIn('env = spawn_env(os.environ, _execution_id(getattr(self, "_spawn"', src)  # opencode
        self.assertNotIn("_inherited_spawn_env", src)
        self.assertNotIn('env = {**os.environ, "CODEX_HOME"', src)
        self.assertNotIn("        env = {**os.environ}\n", src)
        self.assertNotIn("child_env = {\n            **os.environ", src)


if __name__ == "__main__":
    unittest.main()
