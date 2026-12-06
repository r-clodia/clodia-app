"""Pack runtime: one Python env and one Node prefix per pack (clodia-platform#753).

Small, typed operations for pack setup. These deliberately avoid exposing a
general shell: Sysadmin can install declared pip/npm packages into a pack's
own env and verify binaries, but cannot run arbitrary commands.

Layout, under `packs/_env/<pack>/` (`<pack>` is the name a pack's backends are
stamped with, `_admin` for an admin-mounted backend with no stamp):

    env/          uv venv (`--relocatable`: it is built in `.staging/` and moved)
    env.lock      the resolved specs (`uv pip compile`)
    specs.in      what was asked: the plugins' `requires.pip` and
                  `mcp/requirements.txt`, plus what the install verbs added
    node/         `npm --prefix`: `node_modules/.bin`, `src/<name>/` for git sources
    extra.json    specs added by `packs.install_pip`/`install_npm`
    fingerprint   hash of the specs the env was built from

Not `packs/<pack>/` itself: that directory holds the orchestrator's
`pack.yaml`, and an env is rebuilt and pruned by the gateway alone.

A spawned backend sees its pack's env first on `PATH` and NO `PYTHONPATH`:
nothing of the gateway's interpreter reaches it — natively the gateway is a
frozen executable whose site-packages cannot be shared (#762), and one pack's
`mcp>=2` must not change another pack's `mcp` (#458).
"""
from __future__ import annotations

import hashlib
import importlib.metadata as _md
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from clodia_common import paths as _paths

LOG = logging.getLogger("clodia-tools.pack_runtime")

#: The env of a backend no pack stamped (an admin mount, a loose plugin).
ADMIN = "_admin"
_CMD_TIMEOUT = int(os.environ.get("CLODIA_PACK_INSTALL_TIMEOUT", "600"))
#: What a plugin's Python stdio server needs when it does not say so: the
#: version every first-party pack declares.
DEFAULT_MCP_SPEC = "mcp>=1.2,<2"
#: Where `requires.node_git` repositories are fetched from; a test points it
#: at a local directory.
_GIT_BASE_ENV = "CLODIA_NODE_GIT_BASE"

_PIP_SPEC = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9_,.-]+\])?([<>=!~]=?[A-Za-z0-9.*+!_,:<>=~.-]+)?$"
)
_NPM_SPEC = re.compile(
    r"^(@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+(@[A-Za-z0-9._~^<>=*-]+)?$"
)
_COMMAND = re.compile(r"^[A-Za-z0-9._+-]+$")
_PACK = re.compile(r"^(?:_admin|[a-z0-9][a-z0-9._-]{0,63})$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_PYTHONS = ("python", "python3")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(pack: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(pack, threading.Lock())


def _tail(text: str, limit: int = 4000) -> str:
    return (text or "")[-limit:]


def _run(argv: list[str], *, env: dict[str, str] | None = None,
         cwd: Path | None = None) -> dict:
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, timeout=_CMD_TIMEOUT,
                              check=False, env=env, cwd=None if cwd is None else str(cwd))
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "returncode": None, "stdout_tail": "", "stderr_tail": str(e)}
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout_tail": _tail(proc.stdout),
        "stderr_tail": _tail(proc.stderr),
    }


# -- where -----------------------------------------------------------------------
def envs_root() -> Path:
    return _paths.pack_envs()


def env_root(pack: str) -> Path:
    if not _PACK.fullmatch(str(pack or "")):
        raise ValueError(f"nome di pack non ammesso: {pack!r}")
    return envs_root() / pack


def _bin(venv: Path) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin")


def _node_bin(root: Path) -> Path:
    return root / "node" / "node_modules" / ".bin"


def _python_of(venv: Path) -> Path:
    return _bin(venv) / ("python.exe" if os.name == "nt" else "python")


def _uv() -> str:
    return os.environ.get("CLODIA_UV") or "uv"


def _base_python() -> str:
    """The interpreter a pack env is built on: `CLODIA_RUNTIME_PYTHON` (the app
    sets it, never to the signed gateway binary, #762); from source the
    gateway's own interpreter is a normal Python; otherwise uv finds a 3.12."""
    explicit = os.environ.get("CLODIA_RUNTIME_PYTHON")
    if explicit:
        return explicit
    return "3.12" if getattr(sys, "frozen", False) else sys.executable


# -- what --------------------------------------------------------------------------
def _yaml(path: Path) -> dict:
    import yaml
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001 — an unreadable manifest declares nothing
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _installed_packs() -> dict[str, list[Path]]:
    """`{pack: [plugin dir…]}` from `packs/<pack>/pack.yaml` (`plugins:`).

    Plugins no pack lists belong to `_admin`: their servers are mounted by
    hand, unstamped. A plugin dir that is a symlink is nobody's."""
    plugins_dir = _paths.plugins()
    out: dict[str, list[Path]] = {ADMIN: []}
    listed: set[str] = set()
    for f in sorted(_paths.packs().glob("*/pack.yaml")):
        if f.parent.name.startswith("_"):
            continue
        meta = _yaml(f)
        name = str(meta.get("name") or f.parent.name)
        if not _PACK.fullmatch(name) or name == ADMIN:
            continue
        dirs = out.setdefault(name, [])
        for pl in meta.get("plugins") if isinstance(meta.get("plugins"), list) else []:
            d = plugins_dir / str(pl)
            if re.fullmatch(r"[A-Za-z0-9._-]+", str(pl)) and str(pl) not in (".", "..") \
                    and d.is_dir() and not d.is_symlink():
                dirs.append(d)
                listed.add(str(pl))
    for d in sorted(plugins_dir.glob("*")) if plugins_dir.is_dir() else []:
        if d.name not in listed and d.is_dir() and not d.is_symlink():
            out[ADMIN].append(d)
    return out


def _requirements_txt(path: Path) -> list[str]:
    """Le righe utili di un `requirements.txt` di pack (niente commenti, niente
    opzioni `-r`/`--index-url`)."""
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return []
    out = []
    for line in raw.splitlines():
        spec = line.split("#", 1)[0].strip()
        if spec and not spec.startswith("-"):
            out.append(spec)
    return out


def _canonical(name: str) -> str:
    """Nome di distribuzione normalizzato (PEP 503): `Pillow` e `pillow` sono
    lo stesso pacchetto, e `requires.pip` è scritto a mano nei manifest."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def _dist_name(spec: str) -> str:
    return _canonical(re.split(r"[<>=!~\[;@ ]", spec, 1)[0])


def _add(seq: list, items) -> None:
    for it in items:
        if it and it not in seq:
            seq.append(it)


def _node_git(raw) -> dict:
    """One `requires.node_git` entry, checked: `{name, repo, ref (40 hex), path}`."""
    if not isinstance(raw, dict):
        raise ValueError(f"requires.node_git: voce non valida: {raw!r}")
    name, repo = str(raw.get("name") or ""), str(raw.get("repo") or "")
    ref, sub = str(raw.get("ref") or ""), str(raw.get("path") or ".")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", name):
        raise ValueError(f"requires.node_git: nome non ammesso: {name!r}")
    if not _REPO.fullmatch(repo):
        raise ValueError(f"requires.node_git {name}: repo non ammesso: {repo!r} (owner/nome)")
    if not _SHA.fullmatch(ref):
        raise ValueError(f"requires.node_git {name}: ref deve essere un commit di 40 hex")
    parts = Path(sub).parts
    if Path(sub).is_absolute() or ".." in parts:
        raise ValueError(f"requires.node_git {name}: path fuori dal repository: {sub!r}")
    return {"name": name, "repo": repo, "ref": ref, "path": sub}


def _extra(pack: str) -> dict:
    try:
        data = json.loads((env_root(pack) / "extra.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def declared(pack: str, extra: dict | None = None) -> dict:
    """What a pack's env must hold: `{pip, npm, node_git, mcp_servers}`.

    Sources, merged per plugin of the pack: `requires.pip` **and**
    `<plugin>/mcp/requirements.txt` (studio-legale has only the file,
    business-pack both, #451), `requires.npm`, `requires.node_git`, then what
    the install verbs added (`extra.json`). A plugin with a Python stdio
    server and no spec named `mcp` gets `DEFAULT_MCP_SPEC`: the gateway's
    `mcp` is no longer on the server's path."""
    pip: list[str] = []
    npm: list[str] = []
    git: list[dict] = []
    servers: list[str] = []
    python_server = False
    for d in _installed_packs().get(pack, []):
        meta = _yaml(d / "plugin.yaml")
        req = meta.get("requires") if isinstance(meta.get("requires"), dict) else {}
        _add(pip, [str(s).strip() for s in (req.get("pip") or [])])
        _add(pip, _requirements_txt(d / "mcp" / "requirements.txt"))
        _add(npm, [str(s).strip() for s in (req.get("npm") or [])])
        for raw in req.get("node_git") or []:
            entry = _node_git(raw)
            if entry not in git:
                git.append(entry)
        decl = meta.get("mcp_servers") if isinstance(meta.get("mcp_servers"), dict) else {}
        _add(servers, sorted(decl))
        for spec in decl.values():
            cmd = Path(str((spec or {}).get("command") or "")).name if isinstance(spec, dict) else ""
            if cmd in _PYTHONS:
                python_server = True
    extra = _extra(pack) if extra is None else extra
    _add(pip, [str(s) for s in extra.get("pip") or []])
    _add(npm, [str(s) for s in extra.get("npm") or []])
    if python_server and "mcp" not in {_dist_name(s) for s in pip}:
        pip.append(DEFAULT_MCP_SPEC)
    return {"pip": pip, "npm": npm, "node_git": git, "mcp_servers": servers}


def _fingerprint(specs: dict) -> str:
    body = {k: specs[k] for k in ("pip", "npm", "node_git")}
    body["python"] = _base_python()
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


# -- the installer's environment ----------------------------------------------------
#: Installer configuration that may legitimately come from the gateway's
#: environment (a private index, a registry, a proxy): `uv`, `pip` and `npm`
#: read these, and nothing else of the gateway reaches the installer (#540).
_INSTALLER_PREFIXES = ("PIP_", "UV_", "npm_config_", "NPM_CONFIG_")


def _installer_env() -> dict[str, str]:
    """The environment of the installers, BUILT FROM ZERO (#540, review of
    clodia-tools#414): a source distribution runs its `setup.py`, an npm
    package its scripts — pack code, which must not see
    `CLODIA_ORCHESTRATOR_SECRET` or the vault's path any more than a pack's
    MCP server. The same allowlist, plus the installers' own configuration
    (`_INSTALLER_PREFIXES`), and never a `PYTHONPATH`."""
    env = {k: v for k, v in os.environ.items()
           if k in MCP_ENV_PASSTHROUGH or k.startswith(MCP_ENV_PASSTHROUGH_PREFIXES)
           or k.startswith(_INSTALLER_PREFIXES)}
    env.pop("PYTHONPATH", None)
    env.setdefault("UV_CACHE_DIR", str(_paths.cache() / "uv"))
    env["npm_config_cache"] = env.get("npm_config_cache") or str(_paths.cache() / "npm")
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _validate_specs(specs: list[str], pattern: re.Pattern[str], kind: str) -> list[str]:
    clean = []
    for raw in specs:
        spec = str(raw or "").strip()
        if not spec or not pattern.match(spec):
            raise ValueError(f"{kind}: package spec non ammessa: {raw!r}")
        clean.append(spec)
    if not clean:
        raise ValueError(f"{kind}: nessun package indicato")
    return clean


# -- building ----------------------------------------------------------------------
class _BuildFailed(Exception):
    def __init__(self, step: str, res: dict):
        super().__init__(step)
        self.step, self.res = step, res


def _step(step: str, argv: list[str], env: dict, cwd: Path | None = None) -> None:
    res = _run(argv, env=env, cwd=cwd)
    if not res["ok"]:
        raise _BuildFailed(step, res)


def _build_python(stage: Path, pip: list[str], env: dict) -> None:
    venv = stage / "env"
    _step("uv venv", [_uv(), "venv", "--quiet", "--relocatable", "--python",
                      _base_python(), str(venv)], env)
    (stage / "specs.in").write_text("".join(f"{s}\n" for s in pip), encoding="utf-8")
    py = str(_python_of(venv))
    _step("uv pip compile", [_uv(), "pip", "compile", "--quiet", "--python", py,
                             str(stage / "specs.in"), "-o", str(stage / "env.lock")], env)
    _step("uv pip sync", [_uv(), "pip", "sync", "--quiet", "--python", py,
                          str(stage / "env.lock")], env)


def _build_node(stage: Path, npm_specs: list[str], git: list[dict], env: dict) -> None:
    npm = shutil.which("npm", path=env.get("PATH"))
    if not npm:
        raise _BuildFailed("npm", {"ok": False, "returncode": None, "stdout_tail": "",
                                   "stderr_tail": "npm non disponibile sul PATH del gateway"})
    prefix = stage / "node"
    prefix.mkdir(parents=True, exist_ok=True)
    if npm_specs:
        _step("npm install", [npm, "install", "--prefix", str(prefix), "--omit=dev",
                              "--ignore-scripts", "--no-fund", "--no-audit", *npm_specs], env)
    base = os.environ.get(_GIT_BASE_ENV) or "https://github.com/"
    for entry in git:
        git_bin = shutil.which("git", path=env.get("PATH"))
        if not git_bin:
            raise _BuildFailed("git", {"ok": False, "returncode": None, "stdout_tail": "",
                                       "stderr_tail": "git non disponibile sul PATH del gateway"})
        src = prefix / "src" / entry["name"]
        src.mkdir(parents=True)
        _step(f"git init {entry['name']}", [git_bin, "init", "--quiet", str(src)], env)
        _step(f"git fetch {entry['repo']}", [git_bin, "-C", str(src), "fetch", "--quiet",
                                             "--depth", "1", base.rstrip("/") + "/" + entry["repo"],
                                             entry["ref"]], env)
        _step(f"git checkout {entry['name']}",
              [git_bin, "-C", str(src), "checkout", "--quiet", "FETCH_HEAD"], env)
        head = _run([git_bin, "-C", str(src), "rev-parse", "HEAD"], env=env)
        if head["stdout_tail"].strip() != entry["ref"]:
            raise _BuildFailed(f"git {entry['name']}", {
                **head, "ok": False,
                "stderr_tail": f"HEAD {head['stdout_tail'].strip()!r} non è il ref "
                               f"dichiarato {entry['ref']}"})
        _step(f"npm ci {entry['name']}", [npm, "ci", "--omit=dev", "--ignore-scripts",
                                          "--no-fund", "--no-audit"], env, cwd=src / entry["path"])


#: What a build produces, swapped into place together.
_PRODUCTS = ("env", "env.lock", "specs.in", "node")


def _swap(root: Path, stage: Path) -> None:
    """Move the staged build into place. The old one goes aside first and is
    deleted last, so a crash in between leaves one complete env or the other."""
    aside = root / ".old"
    shutil.rmtree(aside, ignore_errors=True)
    aside.mkdir()
    for name in _PRODUCTS:
        if (root / name).exists():
            os.replace(root / name, aside / name)
    for name in _PRODUCTS:
        if (stage / name).exists():
            os.replace(stage / name, root / name)
    shutil.rmtree(aside, ignore_errors=True)


def _build(pack: str, extra: dict | None) -> dict:
    root = env_root(pack)
    specs = declared(pack, extra)
    fp = _fingerprint(specs)
    out = {"pack": pack, "specs": {k: specs[k] for k in ("pip", "npm", "node_git")},
           "python": None, "node": None, "stderr_tail": ""}
    wants_python = bool(specs["pip"])
    wants_node = bool(specs["npm"] or specs["node_git"])
    try:
        current = (root / "fingerprint").read_text(encoding="utf-8").strip()
    except OSError:
        current = ""
    if current == fp and (not wants_python or (root / "env").is_dir()):
        return {**out, "ok": True, "unchanged": True,
                "python": str(_python_of(root / "env")) if wants_python else None,
                "node": str(_node_bin(root)) if wants_node else None}
    _paths.make_private(root)
    stage = root / ".staging"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    env = _installer_env()
    try:
        if wants_python:
            _build_python(stage, specs["pip"], env)
        if wants_node:
            _build_node(stage, specs["npm"], specs["node_git"], env)
    except _BuildFailed as e:
        shutil.rmtree(stage, ignore_errors=True)
        LOG.warning("pack env %s: %s fallito, resta l'env precedente", pack, e.step)
        return {**out, **e.res, "ok": False, "step": e.step}
    _swap(root, stage)
    shutil.rmtree(stage, ignore_errors=True)
    (root / "fingerprint").write_text(fp + "\n", encoding="utf-8")
    LOG.info("pack env %s: costruito (%d pip, %d npm, %d git)", pack,
             len(specs["pip"]), len(specs["npm"]), len(specs["node_git"]))
    return {**out, "ok": True, "unchanged": False,
            "python": str(_python_of(root / "env")) if wants_python else None,
            "node": str(_node_bin(root)) if wants_node else None}


def _known(pack: str) -> None:
    if not _PACK.fullmatch(str(pack or "")):
        raise ValueError(f"nome di pack non ammesso: {pack!r}")
    if pack != ADMIN and pack not in _installed_packs():
        raise ValueError(f"pack non installato: {pack!r}")


def install_pack_env(pack: str) -> dict:
    """Build (or confirm) a pack's env from what it declares. Idempotent: an
    unchanged fingerprint is `unchanged: true`. A failed build leaves the
    previous env in place.

    `{ok, pack, python, node, specs, stderr_tail, unchanged?, step?}`."""
    _known(pack)
    with _lock(pack):
        return _build(pack, None)


def _install_extra(pack: str, kind: str, specs: list[str]) -> dict:
    _known(pack)
    with _lock(pack):
        extra = _extra(pack)
        merged = list(extra.get(kind) or [])
        _add(merged, specs)
        new = {**extra, kind: merged}
        res = _build(pack, new)
        if res["ok"] and new != extra:
            # Recorded only once it built: a spec that does not resolve must not
            # break every later rebuild of the pack.
            path = _paths.make_private(env_root(pack)) / "extra.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(new, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, path)
            # The fingerprint above already counted the new spec.
        return {**res, "packages": specs}


def install_pip(pack: str, packages: list[str]) -> dict:
    """`packages: []` builds the pack's env from what it declares only (a pack
    whose sole dependency is a `requires.node_git` source, #763)."""
    if not packages:
        return {**install_pack_env(pack), "packages": []}
    return _install_extra(pack, "pip", _validate_specs(packages, _PIP_SPEC, "pip"))


def install_npm(pack: str, packages: list[str]) -> dict:
    if not packages:
        return {**install_pack_env(pack), "packages": []}
    return _install_extra(pack, "npm", _validate_specs(packages, _NPM_SPEC, "npm"))


def remove_pack_env(pack: str) -> bool:
    root = env_root(pack)
    with _lock(pack):
        if not root.exists():
            return False
        shutil.rmtree(root)
        return True


def reconcile() -> dict:
    """At gateway start: build what changed, drop envs of removed packs, and
    delete the shared runtime of before #753 (`packs/_runtime`).

    `{built, failed, unchanged, removed}`. Never raises: a pack that does not
    build keeps its previous env and is named in `failed`."""
    out: dict[str, list] = {"built": [], "failed": [], "unchanged": [], "removed": []}
    try:
        installed = _installed_packs()
    except Exception as e:  # noqa: BLE001
        LOG.warning("pack env: pack installati non leggibili (%s)", e)
        return out
    for pack in sorted(installed):
        try:
            specs = declared(pack)
            if not (specs["pip"] or specs["npm"] or specs["node_git"]):
                continue
            res = install_pack_env(pack)
        except Exception as e:  # noqa: BLE001 — one pack never stops the others
            out["failed"].append({"pack": pack, "error": str(e)[:300]})
            continue
        if not res["ok"]:
            out["failed"].append({"pack": pack, "step": res.get("step"),
                                  "error": res.get("stderr_tail", "")[-300:]})
        else:
            out["unchanged" if res.get("unchanged") else "built"].append(pack)
    root = envs_root()
    for d in sorted(root.glob("*")) if root.is_dir() else []:
        if d.is_dir() and d.name not in installed and _PACK.fullmatch(d.name):
            if remove_pack_env(d.name):
                out["removed"].append(d.name)
    legacy = _paths.packs() / "_runtime"
    if legacy.exists():
        shutil.rmtree(legacy, ignore_errors=True)
        out["removed"].append("_runtime")
    return out


# -- a backend's process --------------------------------------------------------------
#: The gateway variables a pack's MCP server process may see (#540). An
#: allowlist, never a list of what to remove: a list of exclusions forgets the
#: next secret someone adds to the gateway's environment. Locale, certificates
#: and proxies are how a process talks to the world; `CLODIA_HOME` is where
#: first-party servers find their own data (#750; `CLODIA_DATA` before). What a
#: backend needs beyond these it declares in its own `env` (vault references
#: included), where the admin who mounts it sees it.
MCP_ENV_PASSTHROUGH = frozenset({
    "PATH", "HOME", "LANG", "LANGUAGE", "TZ", "TMPDIR",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "all_proxy",
    "PYTHONUNBUFFERED", "PYTHONIOENCODING", "PYTHONDONTWRITEBYTECODE",
    "CLODIA_HOME",
})
MCP_ENV_PASSTHROUGH_PREFIXES = ("LC_",)
#: Resolved at spawn in a stdio backend's `command`/`args`/`env`.
PACK_ENV_PLACEHOLDER = "${CLODIA_PACK_ENV}"


def pack_of(b: dict) -> str:
    """The env a backend runs in: its pack stamp, or `_admin`."""
    pack = str((b or {}).get("pack") or "")
    return pack if pack and pack != ADMIN and _PACK.fullmatch(pack) else ADMIN


def runtime_path(pack: str = ADMIN, base: str | None = None) -> str:
    root = env_root(pack)
    if base is None:
        base = os.environ.get("PATH", "")
    return os.pathsep.join([str(_bin(root / "env")), str(_node_bin(root)), base])


def backend_env(b: dict, source: dict[str, str] | None = None) -> dict[str, str]:
    """The environment of a pack's MCP server process, BUILT FROM ZERO (#540):
    `MCP_ENV_PASSTHROUGH`, the pack's env and Node bins first on `PATH`,
    `VIRTUAL_ENV`, and **no** `PYTHONPATH` (#753). The backend's declared
    `env` is added by the caller."""
    src = os.environ if source is None else source
    env = {k: v for k, v in src.items()
           if k in MCP_ENV_PASSTHROUGH or k.startswith(MCP_ENV_PASSTHROUGH_PREFIXES)}
    pack = pack_of(b)
    env["PATH"] = runtime_path(pack, env.get("PATH", ""))
    venv = env_root(pack) / "env"
    if venv.is_dir():
        env["VIRTUAL_ENV"] = str(venv)
    return env


def resolve_stdio(b: dict, command: str, args: list[str],
                  env: dict[str, str]) -> tuple[str, list[str], dict[str, str]]:
    """`${CLODIA_PACK_ENV}` → the pack's env root, and a bare `python`/
    `python3` → the env's interpreter (the spawn does not search `PATH` the
    same way on every platform)."""
    root = str(env_root(pack_of(b)))

    def sub(v):
        return v.replace(PACK_ENV_PLACEHOLDER, root) if isinstance(v, str) else v
    command, args = sub(command), [sub(a) for a in args]
    env = {k: sub(v) for k, v in env.items()}
    py = _python_of(Path(root) / "env")
    if command in _PYTHONS and py.exists():
        command = str(py)
    return command, args, env


# -- diagnostics ----------------------------------------------------------------------
def site_packages(pack: str) -> list[str]:
    venv = env_root(pack) / "env"
    found = list(venv.glob("lib/python*/site-packages")) + list(venv.glob("Lib/site-packages"))
    return [str(p) for p in sorted(found) if p.is_dir()]


def _installed_distributions(pack: str) -> set[str]:
    names: set[str] = set()
    for dist in _md.distributions(path=site_packages(pack)):
        name = (dist.metadata["Name"] if dist.metadata else None) or ""
        if name:
            names.add(_canonical(name))
    return names


def missing_requirements() -> list[dict]:
    """The pip specs each installed pack declares that ITS OWN env lacks.

    `[{pack, missing: [spec...], mcp_servers: [...]}]`, empty when all is
    well (#451: a backend with a missing dependency failed silently).

    SHORTCUT: confronta i NOMI, non i vincoli di versione. Regge per il caso
              che si vuole cogliere (il pacchetto non c'è affatto).
    """
    out: list[dict] = []
    try:
        packs = sorted(_installed_packs())
    except Exception as e:  # noqa: BLE001 — diagnostica, mai un blocco
        LOG.warning("requisiti dei pack non verificabili: %s", e)
        return []
    for pack in packs:
        try:
            info = declared(pack)
        except ValueError as e:
            LOG.warning("pack %s: dichiarazioni non valide (%s)", pack, e)
            continue
        if not info["pip"]:
            continue
        installed = _installed_distributions(pack)
        missing = [s for s in info["pip"] if _dist_name(s) not in installed]
        if missing:
            out.append({"pack": pack, "missing": missing, "mcp_servers": info["mcp_servers"]})
    return out


def check_command(command: str, pack: str = ADMIN) -> dict:
    cmd = str(command or "").strip()
    if not _COMMAND.match(cmd):
        raise ValueError(f"comando non ammesso: {command!r}")
    path = runtime_path(pack)
    found = shutil.which(cmd, path=path)
    return {
        "command": cmd,
        "found": bool(found),
        "path": found or "",
        "runtime_path": path,
    }
