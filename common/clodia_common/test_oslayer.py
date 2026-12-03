"""clodia-platform#749 — the OS layer lists, kills and fails closed."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import unittest
from unittest import mock

import psutil

from clodia_common import oslayer


def _spawn_tree() -> subprocess.Popen:
    """A child that forks a grandchild and both sleep."""
    code = ("import subprocess, sys, time; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "time.sleep(60)")
    return subprocess.Popen([sys.executable, "-c", code])


def _wait_children(pid: int, n: int) -> list[int]:
    for _ in range(100):
        kids = oslayer.descendants(pid)
        if len(kids) >= n:
            return kids
        time.sleep(0.05)
    return oslayer.descendants(pid)


class OSLayerTests(unittest.TestCase):
    def test_lists_its_own_child(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(child.kill)
        procs = {p.pid: p for p in oslayer.list_processes()}
        self.assertIn(child.pid, procs)
        me = procs[child.pid]
        self.assertEqual(me.ppid, os.getpid())
        if hasattr(os, "getuid"):
            self.assertEqual(me.uid, os.getuid())
        self.assertIn(child.pid, [p.pid for p in oslayer.processes_of_uid(os.getuid())])

    def test_kill_tree_kills_a_forked_grandchild(self):
        child = _spawn_tree()
        self.addCleanup(lambda: child.poll() is None and child.kill())
        kids = _wait_children(child.pid, 1)
        self.assertTrue(kids, "the grandchild did not start")
        oslayer.kill_tree(child.pid, grace_s=2)
        child.wait(timeout=5)
        for pid in kids:
            self.assertTrue(oslayer.wait_gone(pid, 5), f"grandchild {pid} survived")

    def test_access_denied_raises_unsupported(self):
        with mock.patch.object(psutil, "pids", side_effect=psutil.AccessDenied()):
            with self.assertRaises(oslayer.OSLayerUnsupported):
                oslayer.list_processes()
        with mock.patch.object(psutil.Process, "children", side_effect=psutil.AccessDenied()):
            with self.assertRaises(oslayer.OSLayerUnsupported):
                oslayer.descendants(os.getpid())

    def test_listeners_of_a_process(self):
        s = socket.socket()
        self.addCleanup(s.close)
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        self.assertIn(("127.0.0.1", port), oslayer.listeners(os.getpid()))
        name = "net_connections" if hasattr(psutil.Process, "net_connections") else "connections"
        with mock.patch.object(psutil.Process, name, side_effect=psutil.AccessDenied()):
            with self.assertRaises(oslayer.OSLayerUnsupported):
                oslayer.listeners(os.getpid())

    def test_base_path_has_homebrew_on_macos(self):
        self.assertEqual("/opt/homebrew/bin" in oslayer.BASE_PATH, sys.platform == "darwin")


if __name__ == "__main__":
    unittest.main()
