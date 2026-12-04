"""terra, 4 Dec 2026 — `/api/gate/pending` blocked the agent-server's loop.

The web UI polls it. Its call to the gateway was synchronous on the event loop:
with the gateway slow, the whole agent-server stopped, including the routes
the gateway itself was waiting on. The gateway calls of the gate routes now
run in a thread.
"""
from __future__ import annotations

import asyncio
import time
import unittest
from unittest import mock

from server.api import gate as G


class _Resp:
    status_code = 200

    def json(self):
        return {"requests": []}


class PendingOffLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_loop_keeps_running_while_the_gateway_is_slow(self):
        def slow_gw(*a, **k):
            time.sleep(0.6)
            return _Resp()

        ticks = []

        async def ticker():
            while True:
                ticks.append(time.monotonic())
                await asyncio.sleep(0.05)

        with mock.patch.object(G, "_gw", slow_gw), \
                mock.patch.object(G, "_principal_from_request", return_value="davide"):
            t = asyncio.create_task(ticker())
            resp = await G.pending(object())
            t.cancel()
        self.assertEqual(resp.status_code, 200)
        self.assertGreater(len(ticks), 5, "the event loop was blocked during the gateway call")


if __name__ == "__main__":
    unittest.main()
