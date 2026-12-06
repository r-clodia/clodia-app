"""clodia-platform#751 — `/health` from `build-info.json`, never from git."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest import mock

from . import health


class BuildInfoTests(unittest.TestCase):
    def test_file_present(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"version": "0.17.0", "commit": "abc1234", "built_at": "2026-12-06T18:00:00+00:00",
                       "sdk_version": "0.2.189"}, f)
        self.addCleanup(os.unlink, f.name)
        info = health.load_build_info(f.name)
        self.assertEqual((info["version"], info["commit"]), ("0.17.0", "abc1234"))
        with mock.patch.object(health, "_BUILD", info):
            out = asyncio.run(health.health())
        self.assertEqual(out["platform"], "v0.17.0")
        self.assertEqual(out["commit"], "abc1234")

    def test_file_absent_is_dev(self):
        info = health.load_build_info("/nonexistent/build-info.json")
        self.assertEqual(set(info.values()), {"dev"})
        with mock.patch.object(health, "_BUILD", info):
            out = asyncio.run(health.health())
        self.assertEqual((out["platform"], out["commit"]), ("dev", "dev"))

    def test_no_git_subprocess(self):
        import inspect
        self.assertNotIn("import subprocess", inspect.getsource(health))


if __name__ == "__main__":
    unittest.main()
