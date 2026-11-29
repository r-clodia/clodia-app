"""The environment a spawn's runtime process starts with — the same rules for
claude, codex and opencode (clodia-platform#471, #463).

## A spawn starts from an allowlist, not from the orchestrator's env (#770)

Natively the orchestrator runs with the person's whole login environment, so
"copy it and remove what we know is secret" is no longer safe. A spawn now
gets only the names in `spawn_env_allowlist.json` (`inherited`, plus the
`LC_*` locale variables), its own `HOME`, and `forced`. Everything a runtime
needs beyond that (provider credential, OTel, sandbox, runtime config) the
caller adds afterwards, and only names the same file lists as
`caller_names`/`caller_prefixes`. In phase 2 the app's launch broker re-applies
the file, so a compromised orchestrator cannot widen a spawn's env.

## Orchestrator-only secrets never reach a spawn (#471)

`CLODIA_ORCHESTRATOR_SECRET` is the bootstrap key of the gateway's minting:
whoever holds it has the gateway mint any identity. `GIT_TOKEN` is the
platform's PAT. The claude runtime dropped both since M3++; codex and opencode
built their env from `os.environ` and inherited them. One function now builds
it for all three, so a fourth runtime cannot forget.

## The egress label (#463)

The egress proxy sees `host:port` of a CONNECT and nothing inside it, so the
proxy record of a request can be joined to its turn only through what the
CONNECT itself carries: the proxy credentials. Every proxy variable the spawn
inherits becomes `http://<spawn>:<tag>@egress-proxy:8888`, with

    tag = HMAC-SHA256(orchestrator secret, "clodia-egress-attribution/v1|" + spawn)[:32]

— the same function as `audit.trace.egress_tag` in clodia-tools, which checks
it when the proxy reports the request. The spawn holds its own tag and not the
secret, so it cannot produce another spawn's. The tag is a label, not a
credential that opens anything: the proxy serves an unlabelled request too.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
from pathlib import Path
from typing import Mapping
from urllib.parse import quote, urlsplit, urlunsplit

#: Secrets of the orchestrator, never of a spawn.
ORCHESTRATOR_ONLY = ("CLODIA_ORCHESTRATOR_SECRET", "GIT_TOKEN")
#: The variables cooperative clients read for their proxy, both spellings.
PROXY_VARS = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY",
              "https_proxy", "http_proxy", "all_proxy")

#: The allowlist (#770). Loaded once; a missing or malformed file is an import
#: error, never an empty list that would quietly pass everything or nothing.
ALLOWLIST_FILE = Path(__file__).with_name("spawn_env_allowlist.json")
_ALLOW = json.loads(ALLOWLIST_FILE.read_text(encoding="utf-8"))
INHERITED: tuple[str, ...] = tuple(_ALLOW["inherited"])
INHERITED_PREFIXES: tuple[str, ...] = tuple(_ALLOW["inherited_prefixes"])
FORCED: dict[str, str] = dict(_ALLOW["forced"])
CALLER_NAMES: frozenset[str] = frozenset(_ALLOW["caller_names"])
CALLER_PREFIXES: tuple[str, ...] = tuple(_ALLOW["caller_prefixes"])


def caller_may_add(name: str) -> bool:
    """`name` is one a runtime may add to a spawn's env after `spawn_env`."""
    return name in CALLER_NAMES or name.startswith(CALLER_PREFIXES) or name in FORCED


_SPAWN_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
_EGRESS_DOMAIN = b"clodia-egress-attribution/v1|"


def egress_tag(spawn: str | None, secret: str | None = None) -> str | None:
    """The spawn's proxy credential, or None (no secret, or not a spawn label)."""
    key = (secret if secret is not None
           else os.environ.get("CLODIA_ORCHESTRATOR_SECRET") or "").strip()
    if not key or not spawn or not _SPAWN_LABEL.match(spawn):
        return None
    mac = hmac.new(key.encode("utf-8"), _EGRESS_DOMAIN + spawn.encode("utf-8"),
                   hashlib.sha256)
    return mac.hexdigest()[:32]


def label_proxy_url(url: str, spawn: str, tag: str) -> str:
    """`url` with `spawn:tag@` as its userinfo. A URL that already carries
    credentials is the operator's: left alone."""
    try:
        u = urlsplit(url)
    except ValueError:
        return url
    if not u.scheme or not u.hostname or u.username is not None:
        return url
    netloc = f"{quote(spawn, safe='')}:{tag}@{u.netloc}"
    return urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))


def spawn_env(base: Mapping[str, str], spawn: str | None, *,
              home: str | None = None) -> dict[str, str]:
    """The env a spawn's runtime starts with, built from `base` by allowlist.

    Only `INHERITED` names and `INHERITED_PREFIXES` survive from `base`; the
    runtimes' OTel content-capture switches are stripped (`otel_export`); proxy
    variables are labelled with the spawn when there is a proxy, a spawn and a
    secret to sign with (#463); `HOME` (and its Windows equivalents) is the
    spawn's own directory when given; `FORCED` is applied last. The caller adds
    the provider, OTel and runtime variables afterwards (`caller_may_add`).
    """
    from ..otel_export import strip_content_flags
    env = {k: v for k, v in base.items() if k in INHERITED or k.startswith(INHERITED_PREFIXES)}
    env = strip_content_flags(env)
    tag = egress_tag(spawn)
    if tag:
        for var in PROXY_VARS:
            if env.get(var):
                env[var] = label_proxy_url(env[var], spawn, tag)
    if home:
        env["HOME"] = home
        if sys.platform == "win32":
            env["USERPROFILE"] = home
            env["APPDATA"] = os.path.join(home, "AppData", "Roaming")
            env["LOCALAPPDATA"] = os.path.join(home, "AppData", "Local")
    env.update(FORCED)
    leaked = [k for k in ORCHESTRATOR_ONLY if k in env] + [k for k in env if k.startswith("LANGFUSE_")]
    if leaked:
        # Impossible by construction; guards future edits to INHERITED.
        raise RuntimeError(f"orchestrator-only variables in a spawn env: {sorted(leaked)}")
    return env
