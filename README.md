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

## Layout

| Directory | Component | Imported from |
|---|---|---|
| `gateway/` | MCP gateway | [clodia-tools](https://github.com/r-clodia/clodia-tools) (tags `tools-*`) |
| `orchestrator/` | agent orchestrator | [clodia-logic](https://github.com/r-clodia/clodia-logic) (tags `logic-*`) |
| `web/` | web UI | [clodia-web](https://github.com/r-clodia/clodia-web) (tags `web-*`) |
| `docs/` | ADRs and documentation | |
| `scripts/` | repository tooling: board helper, suite runner, version guard | |

The app has one version, in [`VERSION`](VERSION). The changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

GNU AGPL v3, or a commercial license. See [LICENSING.md](LICENSING.md).
