"""clodia-platform#751 — the orchestrator reaches the gateway's internal
routes over its unix socket when `CLODIA_GATEWAY_INTERNAL_SOCKET` is set."""
from __future__ import annotations

import os
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import requests

from . import gateway_internal as G


class _UnixHTTPServer(HTTPServer):
    address_family = socket.AF_UNIX

    def server_bind(self):
        self.socket.bind(self.server_address)
        self.server_name, self.server_port = "gateway", 0


class _H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = f'{{"path": "{self.path}"}}'.encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_POST = do_GET

    def log_message(self, *a):
        pass


@unittest.skipIf(os.name == "nt", "unix sockets")
class SocketClientTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="gwi751-")
        self.sock = os.path.join(self.dir, "gw.sock")
        self.srv = _UnixHTTPServer(self.sock, _H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)

    def test_requests_and_httpx_go_over_the_socket(self):
        with mock.patch.dict(os.environ, {G.SOCKET_ENV: self.sock,
                                          "CLODIA_TOOLS_MCP_URL": "http://127.0.0.1:9/mcp/"}):
            self.assertEqual(G.base(), "http://gateway")
            r = G.http().get(G.base() + "/internal/x", timeout=5)
            self.assertEqual(r.json(), {"path": "/internal/x"})
            self.assertEqual(G.httpx_get(G.base() + "/internal/y", timeout=5).json(), {"path": "/internal/y"})
            self.assertEqual(G.mcp_like(), "http://gateway/mcp/")

    def test_without_a_socket_it_is_the_tcp_base_and_plain_requests(self):
        with mock.patch.dict(os.environ, {G.SOCKET_ENV: "", "CLODIA_TOOLS_MCP_URL": "http://127.0.0.1:5555/mcp/"}):
            self.assertEqual(G.base(), "http://127.0.0.1:5555")
            self.assertIs(G.http(), requests)


if __name__ == "__main__":
    unittest.main()
