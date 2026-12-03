"""Process primitives behind one OS layer (clodia-platform#749, ADR 0001 §5).

The backends used to read `/proc` directly. Off Linux that silently returned
nothing, and a scan that returns nothing reads as "nothing to kill" or "no
exposed listener": failing open. Everything here goes through psutil and
fails closed. When the platform or its permissions do not allow an answer,
the call raises `OSLayerUnsupported`. The caller then picks the safe side:
kill nothing, treat as exposed, or refuse to start.
"""
from __future__ import annotations

import os
import signal
import sys
import time
from dataclasses import dataclass

import psutil

#: PATH for children: the system directories plus Homebrew on macOS, where
#: node, npx and git live on Apple silicon.
BASE_PATH = ("/opt/homebrew/bin:" if sys.platform == "darwin" else "") + \
    "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class OSLayerUnsupported(RuntimeError):
    """The platform or its permissions do not allow this primitive."""


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    pgid: int | None
    uid: int | None
    started: float
    rss: int
    cwd: str | None
    cmdline: tuple[str, ...]
    status: str = ""          # psutil.STATUS_* ("zombie", "running", …)
    sid: int | None = None    # session id, where the platform has one


def _denied(what: str, e: BaseException) -> OSLayerUnsupported:
    return OSLayerUnsupported(f"{what}: {type(e).__name__}: {e}")


def _pgid(pid: int) -> int | None:
    try:
        return os.getpgid(pid) if hasattr(os, "getpgid") else None
    except (ProcessLookupError, PermissionError):
        return None


def _sid(pid: int) -> int | None:
    try:
        return os.getsid(pid) if hasattr(os, "getsid") else None
    except (ProcessLookupError, PermissionError):
        return None


def _proc(p: psutil.Process) -> Proc | None:
    """One process, or None when it went away. A process we may not inspect
    is skipped by the listing, which still counts as an answer: the fields
    it cannot read are None."""
    try:
        with p.oneshot():
            try:
                uid = p.uids().real
            except (AttributeError, psutil.AccessDenied):
                uid = None
            try:
                cwd = p.cwd() or None
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError):
                cwd = None
            try:
                cmd = tuple(p.cmdline())
            except (psutil.AccessDenied, psutil.ZombieProcess):
                cmd = ()
            try:
                rss = p.memory_info().rss
            except (psutil.AccessDenied, psutil.ZombieProcess):
                rss = 0
            try:
                status = p.status()
            except psutil.AccessDenied:
                status = ""
            return Proc(pid=p.pid, ppid=p.ppid(), pgid=_pgid(p.pid), uid=uid,
                        started=p.create_time(), rss=rss, cwd=cwd, cmdline=cmd,
                        status=status, sid=_sid(p.pid))
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return None


def list_processes() -> list[Proc]:
    """Every process visible to us. Raises OSLayerUnsupported when the
    process table itself cannot be read."""
    try:
        pids = psutil.pids()
    except (psutil.AccessDenied, OSError, NotImplementedError) as e:
        raise _denied("list_processes", e) from e
    out = []
    for pid in pids:
        try:
            p = psutil.Process(pid)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except psutil.AccessDenied as e:
            raise _denied("list_processes", e) from e
        rec = _proc(p)
        if rec is not None:
            out.append(rec)
    return out


def descendants(pid: int) -> list[int]:
    """The pids below `pid`, children first. Empty when `pid` is gone."""
    try:
        return [c.pid for c in psutil.Process(pid).children(recursive=True)]
    except psutil.NoSuchProcess:
        return []
    except (psutil.AccessDenied, NotImplementedError) as e:
        raise _denied("descendants", e) from e


def processes_of_uid(uid: int) -> list[Proc]:
    return [p for p in list_processes() if p.uid == uid]


def kill_tree(pid: int, grace_s: float = 5.0) -> list[int]:
    """SIGTERM `pid` and its descendants, wait `grace_s`, SIGKILL whoever is
    left. Returns the pids signalled."""
    try:
        root = psutil.Process(pid)
        procs = root.children(recursive=True) + [root]
    except psutil.NoSuchProcess:
        return []
    except (psutil.AccessDenied, NotImplementedError) as e:
        raise _denied("kill_tree", e) from e
    return _terminate(procs, grace_s)


def kill_pids(pids: list[int], grace_s: float = 5.0) -> list[int]:
    procs = []
    for pid in pids:
        try:
            procs.append(psutil.Process(pid))
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied as e:
            raise _denied("kill_pids", e) from e
    return _terminate(procs, grace_s)


def _terminate(procs: list[psutil.Process], grace_s: float) -> list[int]:
    hit = []
    for p in procs:
        try:
            p.send_signal(signal.SIGTERM)
            hit.append(p.pid)
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied as e:
            raise _denied("kill", e) from e
    _gone, alive = psutil.wait_procs(procs, timeout=max(grace_s, 0))
    for p in alive:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied as e:
            raise _denied("kill", e) from e
    if alive:
        psutil.wait_procs(alive, timeout=2)
    return hit


def listeners(pid: int) -> list[tuple[str, int]]:
    """The TCP addresses `pid` listens on. Per-process connections need no
    root on macOS, unlike the system-wide table."""
    try:
        p = psutil.Process(pid)
        conns = p.net_connections(kind="tcp") if hasattr(p, "net_connections") \
            else p.connections(kind="tcp")
    except psutil.NoSuchProcess:
        return []
    except (psutil.AccessDenied, NotImplementedError, OSError) as e:
        raise _denied("listeners", e) from e
    return sorted({(c.laddr.ip, c.laddr.port) for c in conns
                   if c.status == psutil.CONN_LISTEN and c.laddr})


def wait_gone(pid: int, timeout_s: float) -> bool:
    """True once `pid` no longer runs (or is a zombie), within `timeout_s`."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.05)
    return False


# -- Linux socket tables -----------------------------------------------------
#: The kernel's socket tables, which carry the owner uid of every socket: the
#: pack services' exposure check reads them (gateway services/launch.py).
#: The mount table of this process (gateway isolation.py reads it to spot a
#: permissionless datadir). Linux only; elsewhere the file does not exist.
MOUNTINFO = "/proc/self/mountinfo"

_NET_TABLES = {"tcp": ("/proc/net/tcp", "/proc/net/tcp6"),
               "udp": ("/proc/net/udp", "/proc/net/udp6")}


def net_tables(kind: str) -> list[str]:
    """The raw `/proc/net/<kind>{,6}` tables. Linux only: elsewhere, or when
    none is readable, OSLayerUnsupported — never an empty list, which would
    read as "no socket"."""
    if not sys.platform.startswith("linux"):
        raise OSLayerUnsupported(f"net_tables({kind}): Linux only")
    out = []
    for name in _NET_TABLES[kind]:
        try:
            with open(name, encoding="ascii") as f:
                out.append(f.read())
        except OSError:
            continue
    if not out:
        raise OSLayerUnsupported(f"net_tables({kind}): no table readable")
    return out


def ephemeral_port_range(default: tuple[int, int] = (32768, 60999)) -> tuple[int, int]:
    """The kernel's ephemeral port range, or `default` when it cannot be read."""
    try:
        with open("/proc/sys/net/ipv4/ip_local_port_range", encoding="ascii") as f:
            lo, hi = f.read().split()[:2]
        return int(lo), int(hi)
    except (OSError, ValueError):
        return default
