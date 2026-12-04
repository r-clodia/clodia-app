"""terra, 4 Dec 2026 — the gateway froze reading a job from the agent-server.

`topic_data._job` read the job record with a synchronous 15-second HTTP call
on the event loop, while the agent-server was blocked calling the gateway:
each waited on the other. Now the read has a short timeout, and on the loop a
record known for less than a minute is served at once and refreshed in a
thread.
"""
from __future__ import annotations

import asyncio
import threading
import time
import unittest
from unittest import mock

from server import topic_data as td
from server.tools import runtime


class JobReadTests(unittest.TestCase):
    def setUp(self):
        td._job_cache.clear()
        td._job_refreshing.clear()
        self.addCleanup(td._job_cache.clear)

    def test_the_job_read_has_a_short_timeout(self):
        seen = {}

        def fake_get(path, timeout=None):
            seen["timeout"] = timeout
            return {"id": 4, "agent": "a"}

        with mock.patch.object(runtime, "_get", fake_get):
            runtime.job_scope(4)
        self.assertLessEqual(seen["timeout"].read, 3.0)

    def test_on_the_loop_a_recent_record_is_served_and_refreshed_in_a_thread(self):
        td._job_cache[4] = (time.monotonic() - 20, {"id": 4, "v": "old"})
        started = threading.Event()
        release = threading.Event()

        def slow(jid):
            started.set()
            release.wait(5)
            return {"id": 4, "v": "new"}

        async def call():
            t0 = time.monotonic()
            job = td._job(4)
            return job, time.monotonic() - t0

        with mock.patch.object(runtime, "job_scope", slow):
            job, took = asyncio.run(call())
            self.assertEqual(job["v"], "old")
            self.assertLess(took, 0.5)                    # the loop did not wait
            self.assertTrue(started.wait(2))              # the refresh runs elsewhere
            release.set()
            for _ in range(50):
                if td._job_cache[4][1]["v"] == "new":
                    break
                time.sleep(0.05)
        self.assertEqual(td._job_cache[4][1]["v"], "new")

    def test_off_the_loop_or_too_old_it_reads_live_and_fails_closed(self):
        td._job_cache[4] = (time.monotonic() - 20, {"id": 4, "v": "old"})
        with mock.patch.object(runtime, "job_scope", return_value={"id": 4, "v": "live"}):
            self.assertEqual(td._job(4)["v"], "live")      # no loop: live read
        td._job_cache[4] = (time.monotonic() - 120, {"id": 4, "v": "old"})

        async def call():
            return td._job(4)

        with mock.patch.object(runtime, "job_scope", side_effect=TimeoutError("slow")):
            with self.assertRaises(PermissionError):
                asyncio.run(call())                         # too old: no stale answer


if __name__ == "__main__":
    unittest.main()
