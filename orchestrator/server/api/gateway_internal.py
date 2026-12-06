"""The orchestrator's way to the gateway's `/internal/*` routes (clodia-platform#751).

In the desktop app the gateway serves its internal routes only on a unix
socket (`CLODIA_GATEWAY_INTERNAL_SOCKET`, 0600), never on the TCP port a spawn
can reach. Every internal call goes through here:

- `base()` — the URL prefix to put before `/internal/...`;
- `http()` — what to call `.get`/`.post`/`.request` on: a `requests.Session`
  bound to the socket, or the `requests` module itself when there is no socket
  (tests, which patch `requests.post`, keep working);
- `httpx_client()` / `httpx_async_client()` — the same for httpx callers.

`CLODIA_TOOLS_MCP_URL` stays what it is for: the MCP URL a spawn connects to.
"""
from __future__ import annotations

import os
import socket
import threading

import httpx
import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection
from urllib3.connectionpool import HTTPConnectionPool

SOCKET_ENV = "CLODIA_GATEWAY_INTERNAL_SOCKET"
SOCKET_BASE = "http://gateway"
_DEFAULT_MCP = "http://clodia-tools:7849/mcp/"


def socket_path() -> str:
    return (os.environ.get(SOCKET_ENV) or "").strip()


def tcp_base() -> str:
    """The gateway's TCP base, from the spawn MCP URL (no socket: tests, dev)."""
    mcp = os.environ.get("CLODIA_TOOLS_MCP_URL", _DEFAULT_MCP).rstrip("/")
    return mcp[: -len("/mcp")] if mcp.endswith("/mcp") else mcp


def base() -> str:
    return SOCKET_BASE if socket_path() else tcp_base()


def mcp_like() -> str:
    """`<base>/mcp/`: for the callers that derive their base by stripping
    `/mcp` from an MCP URL — they keep their code and reach the right place."""
    return base() + "/mcp/"


def httpx_get(url: str, **kw) -> httpx.Response:
    """One GET with httpx, over the socket when there is one."""
    if not socket_path():
        return httpx.get(url, **kw)        # plain: what tests patch
    timeout = kw.pop("timeout", None)
    with httpx_client(timeout=timeout) as c:
        return c.get(url, **kw)


# -- requests over a unix socket ---------------------------------------------
class _UDSConnection(HTTPConnection):
    def __init__(self, path: str, **kw):
        super().__init__("localhost", **kw)
        self._uds_path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        t = self.timeout
        if isinstance(t, (int, float)):
            s.settimeout(t)
        s.connect(self._uds_path)
        self.sock = s


class _UDSPool(HTTPConnectionPool):
    def __init__(self, path: str, **kw):
        super().__init__("localhost", **kw)
        self._uds_path = path

    def _new_conn(self):
        return _UDSConnection(self._uds_path, timeout=self.timeout.connect_timeout)


class _UDSAdapter(HTTPAdapter):
    def __init__(self, path: str):
        super().__init__()
        self._uds_path = path
        self._pool = _UDSPool(path, maxsize=16)

    def get_connection(self, url, proxies=None):
        return self._pool

    def get_connection_with_tls_context(self, request, verify, proxies=None, cert=None):
        return self._pool

    def request_url(self, request, proxies):
        return request.path_url

    def close(self):
        self._pool.close()


_lock = threading.Lock()
_session: requests.Session | None = None
_session_for = ""


def http():
    """`requests`-like: the socket session, or the `requests` module."""
    global _session, _session_for
    path = socket_path()
    if not path:
        return requests
    with _lock:
        if _session is None or _session_for != path:
            s = requests.Session()
            s.trust_env = False               # never a proxy for a local socket
            s.mount(SOCKET_BASE + "/", _UDSAdapter(path))
            _session, _session_for = s, path
        return _session


def httpx_client(**kw) -> httpx.Client:
    path = socket_path()
    if path:
        return httpx.Client(transport=httpx.HTTPTransport(uds=path), base_url=SOCKET_BASE,
                            trust_env=False, **kw)
    return httpx.Client(base_url=tcp_base(), **kw)


def httpx_async_client(**kw) -> httpx.AsyncClient:
    path = socket_path()
    if path:
        return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=path), base_url=SOCKET_BASE,
                                 trust_env=False, **kw)
    return httpx.AsyncClient(base_url=tcp_base(), **kw)


def httpx_post(url: str, **kw) -> httpx.Response:
    """One POST with httpx, over the socket when there is one."""
    if not socket_path():
        return httpx.post(url, **kw)       # plain: what tests patch
    timeout = kw.pop("timeout", None)
    with httpx_client(timeout=timeout) as c:
        return c.post(url, **kw)
