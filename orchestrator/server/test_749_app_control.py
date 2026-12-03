"""clodia-platform#749 — the desktop app's control routes and port.

`/app/inflight` and `/app/wake` answer only with the per-launch secret the
app hands to the orchestrator; otherwise 404, as if they did not exist.
`CLODIA_ORCH_PORT` overrides the port of config.yaml.
"""
from __future__ import annotations

import importlib
import os
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api import app_control
from server.core.models import ClodiaStatus

SECRET = "ab" * 32


class _S:
    def __init__(self, status):
        self.status = status


class AppControlTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(app_control.router)
        self.client = TestClient(app)
        env = mock.patch.dict(os.environ, {"CLODIA_APP_SECRET": SECRET})
        env.start()
        self.addCleanup(env.stop)

    def test_a_missing_or_wrong_secret_is_404(self):
        self.assertEqual(self.client.get("/app/inflight").status_code, 404)
        self.assertEqual(self.client.get("/app/inflight",
                                         headers={app_control.HEADER: "x"}).status_code, 404)
        self.assertEqual(self.client.post("/app/wake").status_code, 404)

    def test_no_secret_configured_means_no_route(self):
        with mock.patch.dict(os.environ, {"CLODIA_APP_SECRET": ""}):
            r = self.client.get("/app/inflight", headers={app_control.HEADER: ""})
        self.assertEqual(r.status_code, 404)

    def test_inflight_counts_the_busy_sessions(self):
        from server.sdk_runtime import session as S
        sessions = [_S(ClodiaStatus.THINKING), _S(ClodiaStatus.IDLE), _S(ClodiaStatus.CANCELLING)]
        with mock.patch.object(S.manager, "list", return_value=sessions):
            r = self.client.get("/app/inflight", headers={app_control.HEADER: SECRET})
        self.assertEqual(r.json(), {"turns_in_flight": 2})

    def test_wake_enters_catch_up(self):
        from server.scheduler import scheduler as sched
        det = mock.Mock()
        with mock.patch.object(sched, "_wake_detector", return_value=det):
            r = self.client.post("/app/wake", headers={app_control.HEADER: SECRET})
        self.assertEqual(r.status_code, 200)
        det.enter.assert_called_once()
        self.assertIn("catch_up", r.json()["done"])


class OrchPortTests(unittest.TestCase):
    def test_the_app_port_overrides_config_yaml(self):
        import server.config as cfg
        with mock.patch.dict(os.environ, {"CLODIA_ORCH_PORT": "54321"}):
            self.assertEqual(importlib.reload(cfg).PORT, 54321)
        importlib.reload(cfg)
        self.assertNotEqual(cfg.PORT, 54321)



class PreClaimTests(unittest.TestCase):
    """Before the instance is claimed the app still needs its controls."""

    def test_the_bootstrap_gate_lets_the_app_routes_through(self):
        from fastapi.testclient import TestClient as _TC
        from server import main
        with mock.patch.object(main.admin, "is_initialized", return_value=False), \
                mock.patch.dict(os.environ, {"CLODIA_APP_SECRET": SECRET}):
            c = _TC(main.create_app())
            self.assertEqual(c.get("/app/inflight").status_code, 404)          # no secret: hidden
            r = c.get("/app/inflight", headers={app_control.HEADER: SECRET})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(c.get("/api/agents").status_code, 423)            # the rest stays closed


if __name__ == "__main__":
    unittest.main()
