"""clodia-platform#770 — every Claude session runs with the permission callback.

The callback used to be wired only when the seed declared bypassPermissions AND
the agent-server ran as root. Natively the orchestrator is never root, so that
path sent `bypassPermissions` to the CLI with no callback, and the file deny list
(#665), the consent tools (#570) and the `Bash(...)` denials stopped applying.
These tests build the options `start()` produces with the SDK client mocked, for
both uids and every declared mode, and exercise the callback they carry.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from . import file_guard
from . import session as S

MODES = (None, "bypassPermissions", "default", "acceptEdits", "plan")


def _start(spawn_dir: Path, *, uid=1000, mode=None, disallowed=(), gated=(),
           auto_approved=()) -> dict:
    """The options `ChatSession.start()` builds, with the SDK client mocked."""
    with mock.patch.object(S, "known_kind", return_value=True):
        sess = S.ChatSession("chan:SEAL-1:t:clodia", kind="clodia")
    captured: dict = {}

    async def _fake_open(self):
        captured.update(self._opts_kwargs)

    patches = [
        mock.patch.object(S.os, "getuid", return_value=uid, create=True),
        mock.patch.object(S, "_materialize_spawn", return_value=(None, spawn_dir)),
        mock.patch.object(S.pki, "mint_session_token", return_value="tok"),
        mock.patch.object(S.ChatSession, "_open_client", _fake_open),
        mock.patch.object(S, "_sandbox_enabled", return_value=False),
        mock.patch.object(S, "_resolve_disallowed_tools", return_value=list(disallowed)),
        mock.patch.object(S, "_resolve_native_denied", return_value=[]),
        mock.patch.object(S, "_resolve_native_gated", return_value=list(gated)),
        mock.patch.object(S, "_resolve_auto_approved", return_value=list(auto_approved)),
        mock.patch.object(S, "_resolve_permission_mode", return_value=mode),
        mock.patch.object(S, "_runtime_model", return_value=None),
        mock.patch.object(S, "_effective_clearance", return_value="SEAL-1"),
        mock.patch.dict(S.KIND_AUTO_INTRO, {}, clear=True),
    ]
    for p in patches:
        p.start()
    try:
        asyncio.run(sess.start())
    finally:
        for p in reversed(patches):
            p.stop()
    captured["_session"] = sess
    return captured


def _decide(opts: dict, tool: str, tool_input: dict):
    return asyncio.run(opts["can_use_tool"](tool, tool_input, mock.MagicMock()))


class TheCallbackIsAlwaysWiredTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.spawn = Path(self._td.name) / "clodia-1"
        self.spawn.mkdir()

    def test_every_uid_and_every_declared_mode(self) -> None:
        for uid in (0, 1000):
            for mode in MODES:
                with self.subTest(uid=uid, mode=mode):
                    opts = _start(self.spawn, uid=uid, mode=mode)
                    self.assertTrue(callable(opts.get("can_use_tool")))
                    self.assertNotEqual(opts.get("permission_mode"), "bypassPermissions")
                    expected = mode if mode in ("default", "acceptEdits", "plan") else "default"
                    self.assertEqual(opts["permission_mode"], expected)

    def test_a_seed_with_no_declared_mode_as_non_root(self) -> None:
        opts = _start(self.spawn, uid=501, mode=None)
        self.assertEqual(opts["permission_mode"], "default")
        self.assertTrue(callable(opts["can_use_tool"]))

    def test_a_protected_path_is_denied_with_the_665_message(self) -> None:
        opts = _start(self.spawn, uid=501)
        target = os.path.join(file_guard.PROTECTED_DIRS[0], "anything")
        with mock.patch.object(file_guard, "_protected",
                               return_value=[file_guard._norm(file_guard.PROTECTED_DIRS[0])]):
            r = _decide(opts, "Read", {"file_path": target})
        self.assertIsInstance(r, PermissionResultDeny)
        self.assertIn("area protetta", r.message)

    def test_bash_rm_is_denied_under_a_non_root_uid(self) -> None:
        opts = _start(self.spawn, uid=501, disallowed=["Bash(rm:*)"])
        r = _decide(opts, "Bash", {"command": "rm -rf x"})
        self.assertIsInstance(r, PermissionResultDeny)
        self.assertIsInstance(_decide(opts, "Bash", {"command": "ls"}), PermissionResultAllow)

    def test_a_gated_native_tool_asks_instead_of_being_silently_denied(self) -> None:
        asked = []

        async def consent(_self, tool, inp):
            asked.append(tool)
            return True, ""

        with mock.patch.object(S.ChatSession, "_native_consent", new=consent, create=True):
            opts = _start(self.spawn, uid=501, disallowed=["WebSearch"], gated=["WebSearch"])
            self.assertNotIn("WebSearch", opts.get("disallowed_tools") or [])
            r = _decide(opts, "WebSearch", {"query": "q"})
        self.assertIsInstance(r, PermissionResultAllow)
        self.assertEqual(asked, ["WebSearch"])

    def test_only_gateway_verbs_are_pre_approved(self) -> None:
        with self.assertLogs(S.LOG, level="WARNING") as logs:
            opts = _start(self.spawn, auto_approved=["mcp__clodia-tools__topics_read", "Read"])
        self.assertEqual(opts["allowed_tools"], ["mcp__clodia-tools__topics_read"])
        self.assertTrue(any("'Read' dropped" in m for m in logs.output))


class TheClientRefusesToOpenWithoutTheCallbackTests(unittest.TestCase):
    def _open(self, opts: dict) -> list:
        sess = object.__new__(S.ChatSession)
        sess._opts_kwargs = opts
        sess.chat_id = "c1"
        started = []

        class _Client:
            def __init__(self, options):
                started.append(options)

        with mock.patch.object(S, "ClaudeSDKClient", _Client), \
                mock.patch.object(S, "ClaudeAgentOptions", lambda **kw: kw):
            with self.assertRaises(RuntimeError) as ctx:
                asyncio.run(sess._open_client())
        self.assertIn("permission callback not wired", str(ctx.exception))
        return started

    def test_no_callback_raises_before_any_subprocess(self) -> None:
        self.assertEqual(self._open({"cwd": "/tmp", "permission_mode": "default"}), [])

    def test_bypass_permissions_never_reaches_the_cli(self) -> None:
        opts = {"cwd": "/tmp", "permission_mode": "bypassPermissions",
                "can_use_tool": S._permission_gate([])}
        self.assertEqual(self._open(opts), [])

    def test_the_assertion_itself(self) -> None:
        S._assert_permission_wiring({"can_use_tool": S._permission_gate([]),
                                     "permission_mode": "default"})
        with self.assertRaises(RuntimeError):
            S._assert_permission_wiring({"can_use_tool": None})


if __name__ == "__main__":
    unittest.main()
