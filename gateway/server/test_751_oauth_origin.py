"""clodia-platform#751 — the OAuth return lands only on the front door.

The desktop window is loaded from `http://127.0.0.1:<port>` (#755), a
loopback origin `callback_redirect` admits. A `tauri://` or
`http://tauri.localhost` origin stays refused: moving the window off the
front door's origin must revisit this guard, not slip past it.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from server import mcp_oauth


class OAuthOriginTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"CLODIA_WEBUI_URL": "http://127.0.0.1:7842",
                                           "CLODIA_ALLOWED_HOSTS": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_the_front_door_origins_are_admitted(self):
        for origin in ("http://127.0.0.1:7842", "http://localhost:7842", "http://[::1]:7842"):
            with self.subTest(origin=origin):
                self.assertTrue(mcp_oauth.callback_redirect(origin).startswith(origin))

    def test_a_webview_origin_is_refused(self):
        for origin in ("tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
                       "http://evil.example:7842"):
            with self.subTest(origin=origin):
                with self.assertRaises(ValueError):
                    mcp_oauth.callback_redirect(origin)


if __name__ == "__main__":
    unittest.main()
