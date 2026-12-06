"""clodia-platform#749 — the gateway's process checks fail closed.

The pack services' checks read `/proc` directly. Off Linux, or with the
tables unreadable, they answered "no listener" and "nothing left under that
uid": failing open. Through `clodia_common.oslayer` an unreadable table now
means exposed, and a process listing that cannot be read means the service
does not start. The desktop app's gateway starts with the `native` self-check.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from clodia_common import oslayer

from server import isolation

_DENIED = oslayer.OSLayerUnsupported("denied")



class NativeSelfCheckTests(unittest.TestCase):
    def test_native_mode_starts_without_probing_and_warns(self):
        with mock.patch.dict(os.environ, {"CLODIA_ISOLATION_SELFCHECK": "native"}), \
                mock.patch.object(isolation, "selfcheck") as probe, \
                mock.patch.object(isolation, "check_datadir_mount") as mount, \
                self.assertLogs(isolation.LOG, "WARNING") as logs:
            isolation.check_at_boot()
        probe.assert_not_called()
        mount.assert_not_called()
        self.assertIn("phase 1: no per-process sandbox (ADR §4)", "\n".join(logs.output))

    def test_enforce_still_refuses_without_isolation(self):
        with mock.patch.dict(os.environ, {"CLODIA_ISOLATION_SELFCHECK": "enforce"}), \
                mock.patch.object(isolation, "selfcheck", return_value="not root"), \
                mock.patch.object(isolation, "check_datadir_mount"):
            with self.assertRaises(SystemExit):
                isolation.check_at_boot()


if __name__ == "__main__":
    unittest.main()
