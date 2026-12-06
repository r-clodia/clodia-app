# Data ownership

All data lives under `CLODIA_HOME`: `~/Library/Application Support/Clodia` on macOS, `%LOCALAPPDATA%\Clodia` on Windows. The desktop app sets it, and without it neither backend starts (clodia-platform#750, ADR 0001 §8). The code reads every path through `clodia_common.paths`; this table is that module in prose.

| Path under `CLODIA_HOME` | Accessor | Was (container) | Written by | Read by |
|---|---|---|---|---|
| `gateway/` (0700) | `gateway_root` | — | gateway | gateway |
| `gateway/vault/` | `gateway_vault` | `/datadir/clodia-vault` (store, policy, audit log, profile files) | gateway | gateway |
| `gateway/topics-store/` | `topics_store` | `/datadir/clodia-vault/topics-store` | gateway | gateway |
| `gateway/state/` | `gateway_state` | `/gateway-state`, plus `human-mcp-grants.json`, `proxy-assertions.json` and `profile.yaml` from `/datadir` | gateway | gateway |
| `gateway/secrets/` | `gateway_secrets` | `/datadir/secrets` | gateway | gateway (the orchestrator until #771) |
| `gateway/pki/` | `pki_public` | `/datadir/pki` | gateway | gateway, orchestrator |
| `gateway/{datastores,deleted,migrations,services,mcp-sandbox,audit,backups,components}/` | `legacy(...)` | the same names under `/datadir` | gateway | gateway |
| `plugins/` | `plugins` | `/datadir/plugins` | gateway (install) | gateway; a pack's backend, read-only |
| `packs/<pack>/pack.yaml` | `packs` | `/datadir/packs` | orchestrator (install) | orchestrator, gateway |
| `packs/_env/<pack>/` | `pack_envs` | none: rebuilt from the installed packs at boot (#753); `/datadir/runtime` is not copied | gateway | gateway; that pack's backends |
| `agents/` | `orch_state` | the orchestrator's directories under `/datadir`: agent-state, jobs, courier, routing, user settings, catalogs, … | orchestrator | orchestrator; the gateway for backup |
| `seeds/<seed>/`, `seeds/<seed>/memory/` | `seeds` | `/datadir/agents` | orchestrator; a seed's spawns write its memory | orchestrator, that seed's spawns |
| `spawns/<id>/` | `spawns` | `/datadir/spawns` | orchestrator, spawn, gateway (transfers) | that spawn, orchestrator |
| `transfers/` | `transfers` | `/shared` | gateway, orchestrator | gateway, orchestrator |
| `logs/` | `logs` | `/datadir/logs` | each process its own file | the person, `logs.tail` |
| `rag/` (`rag.db`, `models/`) | `rag` | — (rag-pg: `cli.py rag import-jsonl` of a rag-search `/export` dump, #758) | gateway (#769) | gateway |
| `run/` (0700) | `run` | — | app, gateway | app, gateway |
| `cache/` | `cache` | — | gateway | gateway |
| `.db-snapshots/` | `db_snapshots` | `/datadir/.db-snapshots` | gateway (#761) | gateway |
| `app.toml` | `app_config` | — | installer, app | app |
| `~/ClodiaShared` (or `local_shared_dir`) | `local_shared` | bind mount on `_shared-local` | the person, gateway | the person, gateway |

## The old datadir

`paths.legacy(rel)` turns a path relative to the old `/datadir` into its new place.
- **First segment `agents`, `spawns`, `plugins`, `packs`, `runtime`, `logs`, `secrets`, `pki`, `clodia-vault` or `.db-snapshots`:** the row of the table above. `clodia-vault/topics-store` becomes `gateway/topics-store`.
- **Gateway-owned directories:** they move under `gateway/`.
- **The three gateway state files:** they move to `gateway/state/`.
- **Everything else:** orchestrator state, under `agents/`.

Both backends go through this map. A file written under one old name is therefore read back from the same place, whichever backend wrote it. The migration of an existing instance (#758) copies `/datadir/<x>` to `legacy(x)`.

## Modes

- `ensure_layout()` creates the directories at 0700 and sets the umask to 077, so new files are 0600.
- `~/ClodiaShared` is the exception: it is the person's folder.
- `selfcheck(role)` stops a backend at start when `CLODIA_HOME` is a symlink, or when `gateway/` is not owned by this user with mode 0700.
