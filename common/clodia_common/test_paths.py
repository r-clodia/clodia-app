"""clodia-platform#750 — the data layout and the old-datadir map."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clodia_common import paths


class PathsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "Clodia"
        # HOME too: local_shared() defaults to ~/ClodiaShared, never the real one here.
        env = mock.patch.dict(os.environ, {"CLODIA_HOME": str(self.root),
                                           "CLODIA_BUNDLE_ROOT": "/bundle",
                                           "HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_a_missing_root_raises(self):
        with mock.patch.dict(os.environ, {"CLODIA_HOME": ""}):
            with self.assertRaisesRegex(RuntimeError, "CLODIA_HOME not set"):
                paths.home()
            with self.assertRaises(RuntimeError):
                paths.legacy("agents")

    def test_the_accessor_table(self):
        r = self.root
        self.assertEqual(paths.gateway_vault(), r / "gateway" / "vault")
        self.assertEqual(paths.topics_store(), r / "gateway" / "topics-store")
        self.assertEqual(paths.gateway_state(), r / "gateway" / "state")
        self.assertEqual(paths.gateway_secrets(), r / "gateway" / "secrets")
        self.assertEqual(paths.pki_public(), r / "gateway" / "pki")
        self.assertEqual(paths.packs_runtime(), r / "packs" / "_runtime")
        self.assertEqual(paths.orch_state(), r / "agents")
        self.assertEqual(paths.seeds(), r / "seeds")
        self.assertEqual(paths.bundle_root(), Path("/bundle"))

    def test_the_old_datadir_map(self):
        r = self.root
        cases = {
            "": r,
            "agents/clodia/agent.yaml": r / "seeds" / "clodia" / "agent.yaml",
            "clodia-vault/topics-store/SEAL-1/x": r / "gateway" / "topics-store" / "SEAL-1" / "x",
            "clodia-vault/store": r / "gateway" / "vault" / "store",
            "secrets/ca.key": r / "gateway" / "secrets" / "ca.key",
            "pki/certs": r / "gateway" / "pki" / "certs",
            "runtime/venv": r / "packs" / "_runtime" / "venv",
            "datastores/p/s/i.db": r / "gateway" / "datastores" / "p" / "s" / "i.db",
            "human-mcp-grants.json": r / "gateway" / "state" / "human-mcp-grants.json",
            "profile.yaml": r / "gateway" / "state" / "profile.yaml",
            "agent-state/x.json": r / "agents" / "agent-state" / "x.json",
            "channel-bindings.json": r / "agents" / "channel-bindings.json",
            "plugins/a/plugin.yaml": r / "plugins" / "a" / "plugin.yaml",
        }
        for rel, want in cases.items():
            self.assertEqual(paths.legacy(rel), want, rel)
        with self.assertRaises(ValueError):
            paths.legacy("../etc/passwd")

    def test_layout_and_selfcheck(self):
        created = paths.ensure_layout()
        self.assertIn(self.root / "gateway", created)
        self.assertEqual(os.stat(self.root / "gateway").st_mode & 0o777, 0o700)
        paths.selfcheck("test")                                  # passes
        os.chmod(self.root / "gateway", 0o755)
        with self.assertRaisesRegex(SystemExit, "0o755"):
            paths.selfcheck("test")
        os.chmod(self.root / "gateway", 0o700)

    def test_a_symlinked_root_is_refused(self):
        real = Path(self.tmp.name) / "real"
        real.mkdir()
        os.symlink(real, self.root)
        paths.ensure_layout()
        with self.assertRaisesRegex(SystemExit, "symlink"):
            paths.selfcheck("test")

    def test_make_private_creates_every_level_0700(self):
        d = paths.make_private(paths.gateway_state())
        for p in (self.root, self.root / "gateway", d):
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o700, p)
        paths.selfcheck("test")                                  # a layout made this way passes

    def test_boot_creates_the_layout_or_exits_78(self):
        self.assertEqual(paths.boot("test"), self.root)
        self.assertTrue(paths.gateway_state().is_dir())
        with mock.patch.dict(os.environ, {"CLODIA_HOME": ""}):
            with self.assertRaises(SystemExit) as cm:
                paths.boot("test")
        self.assertEqual(cm.exception.code, paths.EXIT_CONFIG)
        os.chmod(paths.gateway_root(), 0o755)
        with self.assertRaises(SystemExit) as cm:
            paths.boot("test")
        self.assertEqual(cm.exception.code, 78)

    def test_local_shared_follows_the_setting(self):
        self.assertEqual(paths.local_shared(), Path.home() / "ClodiaShared")
        paths.gateway_state().mkdir(parents=True)
        (paths.gateway_state() / "settings.json").write_text('{"local_shared_dir": "/x/Shared"}')
        self.assertEqual(paths.local_shared(), Path("/x/Shared"))


if __name__ == "__main__":
    unittest.main()
