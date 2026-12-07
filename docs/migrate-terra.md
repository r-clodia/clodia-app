# Migrating terra into the native app

This is clodia-platform#758. terra runs Clodia as a compose stack under the user `clodia`. The native app runs as the owner, `davide`, with its data in `~/Library/Application Support/Clodia`.

The source is only ever read. The compose stack stays as the rollback for seven days.

## 0. Before the switch: a dry run

```sh
# 1. Stop only the two writers, at a quiet time (no turn in flight).
sudo -u clodia -i sh -c 'cd ~/clodia && docker compose stop agent-server clodia-tools'

# 2. Export. The export reads every volume read-only through a throwaway
#    container, and exports the RAG rows from rag-search.
sudo -u clodia -i bash ~davide/…/clodia-app/packaging/migrate/export-compose.sh \
    --compose-dir ~clodia/clodia --out /Users/Shared/terra-$(date +%Y%m%d-%H%M).tar

# 3. Start terra again: the dry run touches nothing of it.
sudo -u clodia -i sh -c 'cd ~/clodia && docker compose start agent-server clodia-tools'

# 4. Hand the bundle to davide, then dry-run it. The dry run imports into a
#    temporary data directory, runs verify, and deletes the temporary directory.
sudo chown davide /Users/Shared/terra-*.tar
clodia-app migrate import --dry-run /Users/Shared/terra-….tar > dry-run.json
```

The report is JSON:
- `verify.ok` must be `true`;
- `warnings` lists the backends that still point at a container of the stack (`drawio-mcp`, `host.docker.internal:8765`, …).

`--no-rag` skips the re-embedding when you only want to check files and topics. Each collection takes minutes on the reference Mac. If the full RAG import would take more than 2 h, import the evening before (#758, «measure before scheduling»).

## 1. The switch

1. Stop `agent-server` and `clodia-tools` on terra, then export a **new** bundle, as in steps 1–2 above.
2. Install the native app if it is not installed yet: `install.sh --native` (or `clodia-app update`). Do not open it.
3. Run `clodia-app migrate import /Users/Shared/terra-….tar`. This does four things:
   - it refuses a data directory that already holds data;
   - it copies everything to the #750 layout, with files 0600 and directories 0700;
   - it turns built-in RAG on, downloads the pinned e5-small model and re-embeds the collections;
   - it runs verify at the end.
4. Open Clodia. At its first start the gateway rebuilds each pack's environment (#753).
5. Merge clodia-packs#77 (it-pack 0.26.0, drawio as a stdio backend), then update it-pack. Remove the backends the import named in `warnings`.
6. Leave terra's stack **stopped**: `docker compose stop`, not `down`. The volumes stay.

## 2. Rollback (seven days)

Quit Clodia, then run `sudo -u clodia -i sh -c 'cd ~/clodia && docker compose up -d'` on terra. Its data is as of the export, so anything written in the app since then is lost (accepted).

After seven days without a rollback, archive the bundle and the volumes read-only (`chmod 0444`, with a `sha256sum` file), as step 6 of #758 describes.

## What does not move

| Source | Why |
| --- | --- |
| `/datadir/runtime` | the shared pack runtime; each pack's environment is rebuilt (#753) |
| `/datadir/mcp-sandbox` | the uid homes of the container sandbox (phase 2) |
| `/datadir/services` | pack services were removed (#753) |
| `/datadir/.db-snapshots` | the container's own snapshots |
| `spawns/<seed>-<n>/` | spawn scratch; `spawn-seq.json` stays |
| `/shared/exchanges/*.clx` | transfer envelopes that expire after 15 minutes |
| `eu-rag-ingest-token` | the token of the old rag-search |

## Not covered yet

- **Vault and secrets** stay plaintext files (0600), as they were in the volumes, until the encrypted vault (#772) imports them.
- **Backup:** restic runs natively only after #761.
- **WhatsApp:** the transport (`clodia-whatsapp-state`) is not migrated; it is a later issue (ADR §11).
