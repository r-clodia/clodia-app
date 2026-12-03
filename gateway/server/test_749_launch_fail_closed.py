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
from server.services import launch

_DENIED = oslayer.OSLayerUnsupported("denied")


class LaunchFailClosedTests(unittest.TestCase):
    def test_unreadable_socket_tables_mean_exposed(self):
        with mock.patch.object(oslayer, "net_tables", side_effect=_DENIED):
            self.assertEqual(launch.exposed_listeners(60001), [launch.UNREADABLE])
            self.assertEqual(launch.exposed_udp(60001), [launch.UNREADABLE])

    def test_readable_tables_are_still_parsed(self):
        tcp = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid\n"
               "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000 60001 0 1\n")
        with mock.patch.object(oslayer, "net_tables", return_value=[tcp]):
            self.assertEqual(launch.exposed_listeners(60001), [])     # loopback only

    def test_no_process_listing_refuses_to_start_a_service(self):
        with mock.patch.object(oslayer, "processes_of_uid", side_effect=_DENIED):
            with self.assertRaises(oslayer.OSLayerUnsupported):
                launch.kill_leftovers(60001)

    def test_leftovers_of_the_uid_are_killed(self):
        procs = [oslayer.Proc(4242, 1, None, 60001, 0.0, 0, None, ())]
        killed = []
        with mock.patch.object(oslayer, "processes_of_uid", return_value=procs), \
                mock.patch("os.kill", lambda pid, sig: killed.append(pid)):
            self.assertEqual(launch.kill_leftovers(60001), 1)
        self.assertEqual(killed, [4242])

    def test_unknown_sessions_are_kept_when_the_table_is_unreadable(self):
        with mock.patch.object(oslayer, "list_processes", side_effect=_DENIED):
            self.assertEqual(launch.live_sessions({11, 12}), {11, 12})
            self.assertEqual(launch.reap_orphans((), {11}), 0)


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
