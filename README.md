# Clodia

Clodia as one desktop app for macOS and Windows: the MCP gateway, the agent
orchestrator and the web UI in a single repository, each agent spawn isolated by
an operating-system sandbox.

**Status: phase 0.** The three components now live here with their full history. The
architecture is [ADR 0001](docs/adr/0001-standalone-desktop.md). The running platform today is the
Docker stack described in
[r-clodia/clodia-platform](https://github.com/r-clodia/clodia-platform).

- Epic: [clodia-platform#759](https://github.com/r-clodia/clodia-platform/issues/759)
- Issues are tracked centrally in
  [clodia-platform](https://github.com/r-clodia/clodia-platform/issues), as for every
  Clodia repository.

## Install on macOS

Built from source, no Apple Developer account needed:

```sh
curl -fsSL https://raw.githubusercontent.com/r-clodia/clodia-app/main/packaging/macos/install.sh | bash -s -- --backend-ssh-host terra
```

Requirements, options and updates (`clodia-app update`): [docs/install-macos.md](docs/install-macos.md).

## Layout

| Directory | Component | Imported from |
|---|---|---|
| `gateway/` | MCP gateway | [clodia-tools](https://github.com/r-clodia/clodia-tools) (tags `tools-*`) |
| `orchestrator/` | agent orchestrator | [clodia-logic](https://github.com/r-clodia/clodia-logic) (tags `logic-*`) |
| `web/` | web UI | [clodia-web](https://github.com/r-clodia/clodia-web) (tags `web-*`) |
| `docs/` | ADRs and documentation | |
| `scripts/` | repository tooling: board helper, suite runner, version guard | |
| `app/` | the desktop app: Tauri window and front door | |
| `packaging/` | build-and-install scripts | |

The app has one version, in [`VERSION`](VERSION). The changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

GNU AGPL v3, or a commercial license. See [LICENSING.md](LICENSING.md).
