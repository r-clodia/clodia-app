"""clodia-platform#749 rule 1 — a chat gone cold keeps its context.

Before: `reap_idle` stopped the CLI, the next `create()` read the history
file only for the title, and a turn sent only the new text, so the reopened
chat had forgotten everything. The same happened on every `_recover_session`
(credential refresh, tool changes, a failed turn). Now the first turn of a
freshly opened client on a chat with history carries a `<prior_conversation>`
preamble; the history file still records only what the person wrote.
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from . import session as S
from .session import ChatSession
from ..core.models import ClodiaStatus


@contextmanager
def _dummy_cm(*_a, **_k):
    class _G:
        def update(self, *_a, **_k):
            pass
    yield _G()


class _FakeClient:
    """Stands in for ClaudeSDKClient: records every query, remembers nothing
    across instances — like a new CLI process."""
    queries: list[str] = []

    def __init__(self, options=None):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def query(self, content):
        _FakeClient.queries.append(content)


def _session(chat_id: str) -> ChatSession:
    sess = ChatSession.__new__(ChatSession)
    sess.chat_id = chat_id
    sess.kind = "clodia"
    sess.title = "test"
    sess.status = ClodiaStatus.IDLE
    sess._client = None
    sess._client_ctx = None
    sess._lock = asyncio.Lock()
    sess._current_turn_task = None
    sess._last_event_at = 0.0
    sess._watchdog_fired = False
    sess._last_usage = {}
    sess._total_tokens = {"input": 0, "output": 0, "runs": 0}
    sess._spawn = None
    sess._sandbox_uid = None
    sess._opts_kwargs = {"cwd": "/tmp"}
    sess.principal = "davide"
    sess._token_principal = "davide"
    sess._runtime_override = None
    return sess


class ColdRestartTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        _FakeClient.queries = []

        async def answer(sess_self):
            return "ok"

        async def idle_watchdog(sess_self, task):
            await asyncio.sleep(3600)

        patches = [
            mock.patch.multiple(S, langfuse_observation=_dummy_cm, langfuse_attributes=_dummy_cm,
                                trace_io=lambda x: x, ClaudeSDKClient=_FakeClient,
                                ClaudeAgentOptions=lambda **k: k,
                                _assert_permission_wiring=lambda *_a: None,
                                _tools_epoch=lambda *_a: 0,
                                _resolve_sessions_dir=lambda kind: Path(self.tmp.name)),
            mock.patch.object(S.bus, "publish", new=mock.AsyncMock()),
            mock.patch.object(S.activity_log, "append"),
            mock.patch.object(S.transcripts, "persist_for"),
            mock.patch.object(S, "_audit_turn_acquired", new=mock.AsyncMock()),
            mock.patch.object(ChatSession, "_collect_response", answer),
            mock.patch.object(ChatSession, "_turn_watchdog", idle_watchdog),
            mock.patch.object(ChatSession, "_refresh_provider_env", return_value=False),
            mock.patch.object(ChatSession, "_refresh_mcp_principal", return_value=False),
            mock.patch.object(ChatSession, "_audit_recover"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _history(self, chat_id):
        f = Path(self.tmp.name) / f"chat-{chat_id}.jsonl"
        return [json.loads(line) for line in f.read_text().splitlines()]

    async def test_a_chat_reaped_and_reopened_remembers_an_earlier_turn(self):
        a = _session("c1")
        await a._open_client()
        await a.send_user_message("the code word is ORCA")
        self.assertNotIn("prior_conversation", _FakeClient.queries[0])   # nothing to recall yet
        await a.stop()                                                    # what reap_idle does
        b = _session("c1")                                                # create() again
        await b._open_client()
        await b.send_user_message("what is the code word?")
        sent = _FakeClient.queries[1]
        self.assertIn("ORCA", sent)
        self.assertIn("<prior_conversation>", sent)
        self.assertTrue(sent.endswith("what is the code word?"))
        users = [m["content"] for m in self._history("c1") if m["role"] == "user"]
        self.assertEqual(users, ["the code word is ORCA", "what is the code word?"])
        # Only the first turn of the new client carries the preamble.
        await b.send_user_message("thanks")
        self.assertEqual(_FakeClient.queries[2], "thanks")

    async def test_a_recovered_session_remembers_too(self):
        a = _session("c2")
        await a._open_client()
        await a.send_user_message("the code word is ORCA")
        self.assertTrue(await a._recover_session())
        await a.send_user_message("what is the code word?")
        self.assertIn("ORCA", _FakeClient.queries[1])

    def test_the_preamble_keeps_the_newest_messages_within_the_budget(self):
        hist = [{"role": "user", "content": f"msg{i} " + "x" * 50} for i in range(10)]
        hist.append({"role": "system", "content": "⏹ interrotto"})
        with mock.patch.object(S, "REHYDRATE_MAX_CHARS", 200):
            p = S._history_preamble(hist)
        self.assertIn("msg9", p)
        self.assertNotIn("msg0", p)
        self.assertNotIn("interrotto", p)
        self.assertLess(p.index("msg8"), p.index("msg9"))                 # oldest first
        long = S._history_preamble([{"role": "assistant", "content": "y" * 10000}])
        self.assertLess(len(long), S.REHYDRATE_MSG_CHARS + 400)
        self.assertEqual(S._history_preamble([]), "")


if __name__ == "__main__":
    unittest.main()
