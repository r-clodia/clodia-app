"""clodia-platform#770 — a spawn's environment is built by allowlist.

Natively the orchestrator runs with the person's whole login environment, so a
spawn gets only the names in `spawn_env_allowlist.json`, its own HOME and the
FORCED variables; the runtimes add their provider, OTel and runtime variables
afterwards, and only names the same file allows.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from . import child_env
from . import session as S

ORCH = {"PATH": "/usr/bin:/bin", "LANG": "it_IT.UTF-8", "LC_ALL": "it_IT.UTF-8",
        "HOME": "/Users/person", "FOO_SECRET": "1", "CLODIA_ORCHESTRATOR_SECRET": "x",
        "GIT_TOKEN": "ghp_x", "ANTHROPIC_API_KEY": "y", "LANGFUSE_SECRET_KEY": "z",
        "SSH_AUTH_SOCK": "/tmp/agent.sock", "AWS_PROFILE": "personal"}


class TheAllowlistFileTests(unittest.TestCase):
    def test_it_loads_and_has_every_section(self) -> None:
        data = json.loads(child_env.ALLOWLIST_FILE.read_text(encoding="utf-8"))
        for key in ("inherited", "inherited_prefixes", "forced", "caller_names", "caller_prefixes"):
            self.assertIn(key, data)
        self.assertEqual(child_env.FORCED, {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})

    def test_no_orchestrator_secret_is_inheritable(self) -> None:
        for name in child_env.ORCHESTRATOR_ONLY:
            self.assertNotIn(name, child_env.INHERITED)
            self.assertFalse(name.startswith(child_env.INHERITED_PREFIXES))

    def test_every_name_a_caller_adds_in_session_is_covered(self) -> None:
        """A runtime that adds a variable the file does not list would be
        stripped by the phase-2 launch broker: catch it here, in the source."""
        src = Path(S.__file__).read_text(encoding="utf-8")
        added = set(re.findall(r'\b(?:child_)?env\["([A-Za-z_][A-Za-z0-9_]*)"\]\s*=', src))
        added |= set(re.findall(r'"(CLODIA_AGENT_[A-Z_]+|CLODIA_REAL_CLI)"\s*:', src))
        self.assertIn("AGENT_CHAT_ID", added)
        missing = sorted(n for n in added if not child_env.caller_may_add(n))
        self.assertEqual(missing, [], f"add these to spawn_env_allowlist.json: {missing}")

    def test_provider_and_otel_variables_are_covered(self) -> None:
        from ..api.providers import all_provider_env_keys
        for name in sorted(all_provider_env_keys()):
            with self.subTest(name=name):
                self.assertTrue(child_env.caller_may_add(name))
        for name in ("OTEL_TRACES_EXPORTER", "CLAUDE_CODE_ENABLE_TELEMETRY", "TRACEPARENT"):
            self.assertTrue(child_env.caller_may_add(name))


class SpawnEnvTests(unittest.TestCase):
    def test_filters_keeps_locale_forces_home(self) -> None:
        env = child_env.spawn_env(ORCH, "clodia-1", home="/tmp/spawn")
        self.assertEqual(env["PATH"], "/usr/bin:/bin")
        self.assertEqual(env["LC_ALL"], "it_IT.UTF-8")
        self.assertEqual(env["HOME"], "/tmp/spawn")
        self.assertEqual(env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"], "1")
        for name in ("FOO_SECRET", "CLODIA_ORCHESTRATOR_SECRET", "GIT_TOKEN",
                     "ANTHROPIC_API_KEY", "LANGFUSE_SECRET_KEY", "SSH_AUTH_SOCK", "AWS_PROFILE"):
            self.assertNotIn(name, env)

    def test_the_orchestrator_only_assertion_guards_future_edits(self) -> None:
        with mock.patch.object(child_env, "INHERITED", child_env.INHERITED + ("GIT_TOKEN",)):
            with self.assertRaises(RuntimeError):
                child_env.spawn_env(ORCH, "clodia-1", home="/tmp/spawn")


class TheClaudeRuntimeEnvTests(unittest.TestCase):
    def test_bedrock_agent_gets_its_variables_and_nothing_of_the_orchestrator(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        spawn = Path(td.name) / "clodia-1"
        spawn.mkdir()
        bedrock = {"CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "eu-west-1",
                   "AWS_BEARER_TOKEN_BEDROCK": "b"}
        with mock.patch.dict(os.environ, ORCH, clear=True), \
                mock.patch("server.api.providers.provider_env", return_value=bedrock):
            from .test_spawn_hardening_permissions import _start
            opts = _start(spawn, uid=501)
        env = opts["env"]
        for name in ("FOO_SECRET", "CLODIA_ORCHESTRATOR_SECRET", "ANTHROPIC_API_KEY"):
            self.assertNotIn(name, env)
        self.assertEqual(env["HOME"], str(spawn))
        self.assertEqual(env["AGENT_CHAT_ID"], "chan:SEAL-1:t:clodia")
        for k, v in bedrock.items():
            self.assertEqual(env[k], v)

    def test_without_a_spawn_dir_home_is_private_and_removed_at_stop(self) -> None:
        sess = object.__new__(S.ChatSession)
        home = S._spawn_home(sess, None)
        self.assertTrue(os.path.isdir(home))
        self.assertNotEqual(home, os.path.expanduser("~"))
        self.assertEqual(S._spawn_home(sess, None), home)      # one per session
        S._drop_private_home(sess)
        self.assertFalse(os.path.exists(home))


class TheCodexAndOpencodeEnvTests(unittest.TestCase):
    def test_codex_turn_env(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        sess = object.__new__(S.CodexChatSession)
        sess.kind, sess.chat_id, sess._spawn = "fullstack-dev", "c1", None
        sess._spawn_dir = Path(td.name)
        sess._codex_home = Path(td.name) / "codex-home"
        sess._runtime_override, sess.principal = {}, None
        sess._sandbox_uid, sess._sandbox_argv, sess._sandbox_env = None, [], {}
        sess._codex_cmd = lambda model: ["codex", "exec", "-"]
        seen = {}

        class _Done(Exception):
            pass

        async def capture(*argv, **kw):
            seen["env"] = kw["env"]
            raise _Done

        with mock.patch.object(S, "_sandbox_enabled", lambda k: False), \
                mock.patch.object(S.pki, "mint_session_token", lambda *a, **k: "tok"), \
                mock.patch.dict(os.environ, ORCH, clear=True), \
                mock.patch("asyncio.create_subprocess_exec", capture):
            with self.assertRaises(_Done):
                asyncio.run(sess._run_codex_once("hi", None))
        env = seen["env"]
        self.assertEqual(env["HOME"], td.name)
        self.assertEqual(env["CODEX_HOME"], str(sess._codex_home))
        for name in ("FOO_SECRET", "CLODIA_ORCHESTRATOR_SECRET", "ANTHROPIC_API_KEY", "SSH_AUTH_SOCK"):
            self.assertNotIn(name, env)

    def test_opencode_builds_its_env_with_spawn_env(self) -> None:
        src = Path(S.__file__).read_text(encoding="utf-8")
        self.assertIn('env = spawn_env(os.environ, _execution_id(getattr(self, "_spawn", None)) or None,\n'
                      '                        home=_spawn_home(self, getattr(self, "_spawn_dir", None)))', src)


if __name__ == "__main__":
    unittest.main()
