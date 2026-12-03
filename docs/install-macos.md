# Install Clodia on macOS

Clodia is built from source on your Mac. No Apple Developer account is
involved: a locally built app carries no quarantine attribute, so Gatekeeper
opens it without warnings (clodia-platform#756, ADR 0001 §13). A turnkey
install is available as a professional service.

## Requirements

| Tool | Check | Install |
|---|---|---|
| macOS 14 or later | `sw_vers -productVersion` | |
| Xcode Command Line Tools | `xcode-select -p` | `xcode-select --install` |
| Rust (rustup) | `rustup --version` | `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \| sh` |
| Node 24 | `node --version` | `brew install node@24`, or `fnm install 24` |

The installer checks each one before building and tells you the exact command
if something is missing. The Rust version itself comes from
`rust-toolchain.toml`; rustup installs it.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/r-clodia/clodia-app/main/packaging/macos/install.sh \
  | bash -s -- --backend-ssh-host terra
```

Options:
- `--backend-ssh-host <host>`: the machine that runs the Clodia backend, reached
  over SSH. Omit it when the backend runs on this Mac.
- `--orchestrator-port N`, `--gateway-port N`: the backend's ports (7842, 7849).
- `--native`: the app runs the gateway and the orchestrator itself, with no Docker
  stack (phase 1 of ADR 0001, clodia-platform#749). It needs `uv`
  (`brew install uv`). See "Native backends" below.
- `--ref <tag|branch|sha>`: build this version instead of the latest release.
- `--repo <url|path>`: build from another clone of clodia-app.

What it does:
1. keeps the source in `~/Library/Caches/Clodia/src`;
2. builds the web and the app;
3. installs `Clodia.app` in `/Applications`, or in `~/Applications` if you
   cannot write to `/Applications`;
4. writes `~/Library/Application Support/Clodia/app.toml` the first time only;
5. installs the `clodia-app` command in `~/.local/bin`.

Every run is logged in `~/Library/Logs/Clodia/`.

## Backend on this Mac

If the Clodia Docker stack runs on the same Mac, its ingress already uses port
7842. Either move the ingress (`AGENT_SERVER_PORT=7852` in the stack's `.env`,
then `docker compose up -d ingress`, and `orchestrator_port = 7852` in
`app.toml`), or give the app another port under `[frontdoor]` in `app.toml`.

## Native backends

With `mode = "native"` under `[backend]` in `app.toml` (written by `--native`), the app does not talk to containers. It starts the gateway and the orchestrator from the source checkout itself.

**Where they come from**
- The source checkout is `[native] source_dir`, by default `~/Library/Caches/Clodia/src`.
- Each backend runs with its own `uv` environment.
- Updates sync those environments again.

**How they run**
- They listen on free ports on 127.0.0.1 only. The gateway starts first, and the orchestrator starts once the gateway answers `/health`.
- A crash restarts the backend after 1, 2, 4… seconds, up to a minute.
- After 5 crashes in 5 minutes it stays down, and the window shows the error with the last lines of its log.
- When you quit the app, both backends stop, together with the agents they started.

**Logs:** `~/Library/Application Support/Clodia/logs/{gateway,orchestrator,app}.log`.

**App menu**
- **Restart Backends** waits for the running turns to finish, then restarts both backends.
- **Open at Login** starts Clodia when you log in.

Until clodia-platform#750, the native backends keep their data in `~/Library/Application Support/Clodia/backend/`, and a native install starts empty. Moving an existing instance into it is clodia-platform#758.

## Update and remove

```sh
clodia-app update            # the latest release, if newer than the installed one
clodia-app update --ref main # a specific branch, tag or commit
clodia-app version
clodia-app uninstall         # keeps your data
clodia-app uninstall --purge # also deletes the data, after typing DELETE
```

"Check for Updates…" in the Clodia menu runs `clodia-app update`: the app
closes, is replaced and reopens. Updates never change `app.toml` or your data.
