"""clodia-platform#751 — the gateway's internal routes leave the public port.

With `CLODIA_GATEWAY_INTERNAL_SOCKET` set (the desktop app), the TCP port
serves only `/mcp`, `/tools/*`, `/proxy/token`, `/clodia/delegations*` and
`/health`; every `/internal/*` route is served on a unix socket, 0600, that
the orchestrator uses. `internal_auth` stays as the second check.
"""
from __future__ import annotations

import asyncio
import os
import socket
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from server import http_app


class SplitTests(unittest.TestCase):
    def test_no_internal_route_on_the_public_app(self):
        public = http_app.build_public_app()
        paths = [getattr(r, "path", "") for r in public.routes]
        self.assertFalse([p for p in paths if p.startswith("/internal")])
        for p in ("/mcp", "/health", "/proxy/token", "/clodia/delegations"):
            self.assertIn(p, paths)

    def test_every_internal_route_is_on_the_internal_app(self):
        whole = {getattr(r, "path", "") for r in http_app.build_app().routes}
        internal = {getattr(r, "path", "") for r in http_app.build_internal_app().routes}
        self.assertEqual(internal, {p for p in whole if p.startswith("/internal")})
        self.assertGreater(len(internal), 50)
        self.assertNotIn("/mcp", internal)


@unittest.skipIf(os.name == "nt", "unix sockets")
class SocketTests(unittest.TestCase):
    def test_the_socket_answers_internal_auth_and_the_port_does_not(self):
        tmp = tempfile.mkdtemp(prefix="gw751-")
        sock = os.path.join(tmp, "run", "gw.sock")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        loop = asyncio.new_event_loop()

        def serve():
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(http_app._serve_split("127.0.0.1", port, sock))
            except Exception:  # noqa: BLE001 — the loop is stopped at the end of the test
                pass
        with mock.patch.object(http_app, "_lifespan", None):
            t = threading.Thread(target=serve, daemon=True)
            t.start()
            for _ in range(100):
                if os.path.exists(sock) and stat.S_IMODE(os.stat(sock).st_mode) == 0o600:
                    break
                time.sleep(0.05)
        self.assertEqual(stat.S_IMODE(os.stat(sock).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(sock)).st_mode), 0o700)
        with httpx.Client(transport=httpx.HTTPTransport(uds=sock), base_url="http://gateway") as c:
            r = c.post("/internal/mint", json={})
        self.assertIn(r.status_code, (401, 403))          # reached internal_auth
        r = httpx.post(f"http://127.0.0.1:{port}/internal/mint", json={})
        self.assertEqual(r.status_code, 404)              # not on the port
        self.assertEqual(httpx.get(f"http://127.0.0.1:{port}/health").status_code, 200)
        loop.call_soon_threadsafe(loop.stop)


if __name__ == "__main__":
    unittest.main()
