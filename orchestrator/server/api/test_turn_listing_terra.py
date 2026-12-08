"""terra, 8 Dec 2026: the channel read around a turn failed under load.

- read BEFORE the turn failed → every recent message of the seed looked new,
  and orders closed five days earlier were served again;
- read AFTER the turn failed (5 s, once, logged at DEBUG) → «nothing posted»:
  the final reply came out twice and the `@` in the turn's own posts woke
  nobody."""
from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from . import channels, topics_client

T0 = datetime(2026, 12, 8, 12, 45, tzinfo=timezone.utc)


async def _no_wait(*_a, **_k):
    return None


def _msg(i, author, ts, text="x"):
    return {"id": f"m{i}", "author": author, "kind": "ai", "ts": ts.isoformat(), "text": text}


class NewMessagesTests(unittest.TestCase):
    def test_a_failed_before_read_does_not_revive_old_orders(self):
        old = _msg(1, "clodia", T0 - timedelta(days=5), "@fact-checker Fase 2 osservatorio")
        new = _msg(2, "clodia", T0 + timedelta(seconds=30), "@fact-checker Fase 2 letsencrypt")
        with patch.object(channels, "_is_known_seed", lambda s: s == "clodia"):
            got = channels._new_ai_messages([], [old, new], "clodia", since=T0)
        self.assertEqual([m["id"] for m in got], ["m2"])

    def test_without_since_it_is_the_key_comparison_as_before(self):
        a, b = _msg(1, "clodia", T0), _msg(2, "clodia", T0)
        with patch.object(channels, "_is_known_seed", lambda s: s == "clodia"):
            self.assertEqual(channels._new_ai_messages([a], [a, b], "clodia"), [b])


class ListForTurnTests(unittest.TestCase):
    def test_a_slow_gateway_is_retried_with_a_longer_timeout(self):
        calls = []

        def flaky(tier, name, limit=200, timeout=None):
            calls.append(timeout)
            if len(calls) == 1:
                raise topics_client.TopicsClientError("timeout")
            return [{"id": "ok"}]
        with patch.object(topics_client, "list_messages", flaky), \
                patch.object(channels.asyncio, "sleep", _no_wait):
            got = asyncio.run(channels._list_for_turn("SEAL-0", "t", "post-turno"))
        self.assertEqual(got, [{"id": "ok"}])
        self.assertEqual(calls, [channels._TURN_LIST_TIMEOUT] * 2)

    def test_a_gateway_that_never_answers_is_none_and_a_warning(self):
        def down(*_a, **_k):
            raise topics_client.TopicsClientError("down")
        with patch.object(topics_client, "list_messages", down), \
                patch.object(channels.asyncio, "sleep", _no_wait), \
                self.assertLogs(channels.LOG, "WARNING") as logs:
            self.assertIsNone(asyncio.run(channels._list_for_turn("SEAL-0", "t", "post-turno")))
        self.assertIn("3 tentativi", logs.output[0])


if __name__ == "__main__":
    unittest.main()
