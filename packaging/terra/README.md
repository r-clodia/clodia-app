# terra on clodia-app (the bridge, clodia-platform#788)

terra runs Clodia in a compose stack owned by the macOS user `clodia`
(`~clodia/clodia`, OrbStack). Until phase 1 of ADR 0001 moves the backend into
the app, this bridge makes that stack run **clodia-app's** code. Containers,
volumes and data stay as they are; only the source of the code changes:

| Service | Before | With the bridge |
|---|---|---|
| agent-server | clones `r-clodia/clodia-logic@main` at start | clones `r-clodia/clodia-app@<tag>`, runs `orchestrator/`, dependencies from `uv.lock` |
| clodia-tools | image built from `repos/clodia-tools` | image `clodia-tools-app` built from `clodia-app/gateway` |
| webui | image built from `repos/clodia-web` | image `clodia-webui-app` built from `clodia-app/web` |

The rest of the stack (rag-pg, rag-search, ingress, egress-proxy, drawio-mcp,
whatsapp) is not touched. In the native app `drawio-mcp` is no longer a
service: it-pack ≥ 0.26.0 runs it as a stdio backend from the pack's own Node
prefix (clodia-platform#763). terra keeps the container until #758.
Likewise `rag-search` and `rag-pg`: natively RAG is built into the gateway
(SQLite + sqlite-vec, clodia-platform#769); #758 moves terra's collections with
`cli.py rag import-jsonl`.

## Switch

```sh
sudo -u clodia -i git clone https://github.com/r-clodia/clodia-app ~clodia/clodia-app-src
sudo -u clodia -i bash ~clodia/clodia-app-src/packaging/terra/switch.sh --dry-run   # look first
sudo -u clodia -i bash ~clodia/clodia-app-src/packaging/terra/switch.sh            # latest release
```

The script does the following:
1. It checks out the release in `~/clodia-app-src`.
2. It writes `~/clodia/docker-compose.override.yml`, which compose reads automatically. It
   never overwrites an override it did not write, and it validates the result first.
3. It rebuilds `clodia-tools` and `webui` and restarts the three services.
4. It waits up to 5 minutes for `/health`, since the first start installs the lock.

Agents' turns in progress are interrupted by the restart.

## Next release, status, rollback

```sh
sudo -u clodia -i bash ~clodia/clodia-app-src/packaging/terra/switch.sh --ref v0.8.6
sudo -u clodia -i bash ~clodia/clodia-app-src/packaging/terra/switch.sh --status
sudo -u clodia -i bash ~clodia/clodia-app-src/packaging/terra/switch.sh --rollback
```

A rollback moves the override aside and restarts the three services on the
previous images, which the switch never overwrote. It needs no rebuild and the
data is untouched. The code is compatible both ways: clodia-app was imported
from exactly the commits terra runs (clodia-logic `b159808`, clodia-tools
`7bcda80`, clodia-web `13c8f7f`), and its changes since add fields without
changing formats.

Tests: `bash packaging/terra/test_switch.sh` (fake docker and curl, local repository).
