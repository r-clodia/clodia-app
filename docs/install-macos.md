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
