"""clodia-platform#749 — `GET /health` on the gateway.

The desktop app's supervisor starts the orchestrator only after the gateway
answers `GET /health` with 200. The route carries no data and needs no caller.
"""
from __future__ import annotations

import asyncio
import json
import unittest

from server import http_app


class HealthTests(unittest.TestCase):
    def test_health_answers_ok_without_a_caller(self):
        resp = asyncio.run(http_app._health(None))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(resp.body), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
