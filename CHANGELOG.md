# Changelog

One version for the whole app, in `VERSION`. Every merge to `main` that bumps it creates the tag
`v<VERSION>` and a GitHub Release with the matching section below.

## 0.23.1 · 2026-12-08

- **The channel read around a turn: the fix of 0.8.9, on main.** It was seen on terra on 8 December.
  - **Failed read before the turn:** agents woke on orders closed days earlier.
  - **Failed read after the turn:** Clodia's orders started nobody, and replies were posted twice.
  - **Fix:**
    - a message older than the start of the turn is never taken as posted by it;
    - both reads retry 3 times with a 20 s timeout, and a failure is a WARNING.

## 0.23.0 · 2026-12-07

- **The migration tools: part 1 of clodia-platform#758.** The procedure for terra is in `docs/migrate-terra.md`.
  - **`packaging/migrate/export-compose.sh`.** It exports a compose instance into one bundle.
    - **Refusals:** it refuses while `agent-server` or `clodia-tools` runs, and refuses an empty `/datadir`.
    - **Parts:** the volumes and binds that the two services mount under `/datadir`, `/gateway-state` and `/shared`, read from `docker compose config`. This is terra's real layout, nested volumes included. Each is read through a throwaway container, read-only, with no network.
    - **RAG:** the rows come from rag-search's `export_collection`.
    - **Manifest:** per-part counts, cross-checked against the tars, and the sha256 of each part. The survey records the last chat activity, the topics, the seeds and the RAG rows.
  - **`cli.py migrate import|verify|compare`, also available as `clodia-app migrate …`.**
    - **`import`:**
      - it checks the bundle first;
      - it refuses a data directory that already holds data;
      - it maps each container path through `paths.legacy()`; a nested volume shadows its parent;
      - it leaves out the shared runtime, the sandbox homes, services, DB snapshots, spawn scratch, expired transfer envelopes and the old rag-search token;
      - it writes 0600 files in 0700 directories, and never overwrites files in `~/ClodiaShared`;
      - it turns built-in RAG on and runs `rag import-jsonl` on the bundle's rows;
      - it warns about backends that still point at a container of the stack;
      - it refuses member names that would leave the data directory.
    - **Options:**
      - `--dry-run` imports into a temporary directory and runs verify;
      - `--topics-only` (decision rule 8) imports only new topics, without minutes or credentials.
    - **`verify`** checks every mapped file and its size, the set of topics, and the RAG counts per collection.
    - **`compare`** applies decision rule 8.
  - **Guards.** The container-path guards exempt `gateway/server/migrate/`, the one place that maps those paths on purpose.
  - **Still to do:** the dry run on terra's real data, the switch, and the seven-day rollback window.

## 0.22.0 · 2026-12-06

- **Built-in RAG, part 2 of clodia-platform#769, which closes it.**
  - **Routing through the gateway.**
    - The orchestrator's responder routing embeds messages through the gateway's new `GET /internal/rag/embed_route` (service role only). It answers 503 until built-in RAG is on and its model is ready, and the routing then falls back to rank.
    - Knowledge-base titles come from `rag_store.list_documents`.
    - `EU_RAG_SEARCH_URL` is gone from the orchestrator, and nothing there calls rag-search any more.
  - **Settings (admin).**
    - New routes: `GET /tools/rag/status`, `POST /tools/rag/enable` (`{enabled}`; turning it on fetches the model in the background), `POST /tools/rag/remotes` (`{id, url, collections, token?}`; the token goes to the vault as `rag_remote_<id>`), and `DELETE /tools/rag/remotes/{id}`.
    - The Settings page has a new "RAG" card.
  - **CLI.**
    - `cli.py rag import-jsonl <file>…` re-embeds a rag-search `/export` dump. It keeps the tier, the document fields and the chunk order, ignores the dump's vectors, and skips documents already imported. #758 uses it on terra.
    - `cli.py rag reembed [--collection X]` recomputes vectors made with another model.
  - **Removed.** `gateway/services/rag-search` and its exception in `check_versions.py`.
  - **Async handlers.** The `/internal/rag/*` handlers now run their synchronous work off the event loop.

## 0.21.0 · 2026-12-06

- **Built-in RAG in the gateway: part 1 of clodia-platform#769.** It runs on SQLite + sqlite-vec, with embeddings from multilingual-e5-small through ONNX Runtime and no torch.
  - **`server/rag/local.py`:**
    - the store is `<data>/rag/rag.db`, in WAL mode with mode 0600;
    - the tables mirror rag-search's, and `collections` gains `embed_model`;
    - the vectors live in a cosine `vec0` table partitioned by collection;
    - it covers the same operations, with the same response shapes: ingest of text and PDF, search, documents, chunks, export, remove, collections, tier and drop;
    - the chunking is copied unchanged from rag-search.
  - **`server/rag/embed.py`:** mean pooling, L2 normalisation, 512 tokens, the `passage:` and `query:` prefixes.
  - **`server/rag/model.py`:** the model is downloaded at the revision pinned in `versions.toml` and checked against both sha256 before it is moved into place.
  - **`server/rag/router.py` and `remote.py`:**
    - the router picks an engine per collection: a collection listed under a remote in `rag.remotes` goes to that rag-search server, and everything else goes to the built-in engine;
    - a remote's token is read from the vault (`rag_remote_<id>`), travels only in the Authorization header, and never appears in a URL, an error or a status;
    - a remote that is down, built-in RAG that is off, or a model that is not ready all give the 502 error callers already handle.
  - **`eu_corpus`** keeps every public function and delegates to the router. `EU_RAG_SEARCH_URL` and the ingest token are gone.
  - **Health.** `runtime.health` reports `rag` (built-in on or off, model state, remotes with the token shown only as present or absent) instead of `rag_ingest`.
  - **Not included, coming in part 2:** routing in the orchestrator through `/internal/rag/embed_route`, the enable/status endpoints and the Settings card, `import-jsonl` and `reembed` on the CLI, and the removal of `services/rag-search`.

## 0.20.0 · 2026-12-06

- **drawio-mcp as a Node stdio backend of it-pack: the clodia-app part of clodia-platform#763.**
  - **`requires.node_git` survives the plugin import.** `plugin.json` or `plugin.yaml` keeps `requires.node_git`, which was dropped before.
  - **Pack setup.** When a pack declares `node_git` and no npm package, the setup calls `packs.install_npm` with `packages: []`. That call builds the pack's environment from its declarations, so the Update installs the server.
  - **New test.** `test_drawio_stdio.py` installs jgraph/drawio-mcp `mcp-app-server` 1.1.1, pinned to `3398377f`, through `requires.node_git`. It then starts the server through the gateway's stdio path and checks four things:
    - stdout carries only JSON-RPC;
    - the tool names match the 1.0.6 list that terra runs (`testdata/drawio-tools-1.0.6.json`: `create_diagram`, `search_shapes`, `get_drawio_reference`);
    - `search_shapes` returns styles;
    - `create_diagram` returns the input cells.
  - **Timing.** A cold start up to the end of `create_diagram` takes 0.48 s on the reference Mac, so there is no keep-alive.
  - **terra README.** It now notes that drawio-mcp is no longer a service in the native app.

## 0.19.0 · 2026-12-06

- **Each pack has its own environment: part 2 of clodia-platform#753, which closes it.** Details are in `docs/pack-envs.md`.
  - **Environments.** Each pack gets a uv venv and an npm prefix under `packs/_env/<pack>/`.
    - Each is built in a staging area and swapped in.
    - A failed build keeps the previous environment.
    - The gateway rebuilds them in the background at start, when the declared specs change.
    - Environments of removed packs are deleted, and so is the old shared `packs/_runtime`.
  - **Backends.** A stdio backend runs in the environment of its pack, or `_admin` when it has none.
    - The pack's bins come first on `PATH`, and there is no `PYTHONPATH`.
    - A bare `python3` command becomes the environment's interpreter.
    - The new `${CLODIA_PACK_ENV}` placeholder resolves to the environment's directory.
    - One pack's `mcp>=2` no longer changes another pack's `mcp`.
  - **`requires.node_git`.** A Node source pinned to a 40-hex commit is fetched into the pack's prefix, and refused unless `HEAD` is that commit.
  - **Verbs.**
    - `packs.install_pip` and `packs.install_npm` take a required `pack` argument.
    - `packs.check_command` takes an optional one.
    - The orchestrator's pack setup sends all of a pack's packages in one call.
  - **Removed.** `runtime_env`, `mcp_backend_env`, the gateway-site-packages-first logic, and `paths.packs_runtime`, replaced by `paths.pack_envs`.

## 0.18.0 · 2026-12-06

- **Pack services removed: part 1 of clodia-platform#753.**
  - **Why.** The native app runs as the person, never as root, so it cannot start a process under another uid. No published pack declared a service.
  - **What is removed.**
    - The services supervisor and launcher (`gateway/server/services/`).
    - The reconcile loop.
    - The `services` key in `/tools` and `/connectors`.
    - The services section of the tools page.
  - **What a pack must use.** A chat relay or a device pairing goes only through a mounted MCP backend of the pack (`relay.backend`, `pairing.backend`, #641).
  - **Refused manifests.** The gateway refuses a manifest that has `services:`, or a relay or pairing written in the `service`/`base` form, and says what to use.
  - **Sandbox limits.** The resource limits of the MCP sandbox now live in `mcp_sandbox.py`.
  - **Docs.** `SCHEMA.md` is updated.

## 0.17.0 · 2026-12-06

- **The front door and the backends, wired for the native app: part 2 of clodia-platform#751, which closes it.**
  - **`/health` from the build.** It shows the version and commit from `build-info.json` (written by `scripts/write-build-info.py`, which the installer runs; the app passes `CLODIA_BUILD_INFO`), with no `git` call. Without the file it says "dev".
  - **Routing.**
    - `/clodia/delegations*` goes to the gateway, which serves it: the delegations page lists again.
    - `/internal/*` and `/app/*` are never served from the front door.
    - The front door also listens on `[::1]`, so `localhost` works either way.
  - **`/tools` token.** In native mode it is new at every launch: the app generates it, the gateway trusts it, and only the front door holds it.
  - **OAuth.** The return lands on the window's own origin (`CLODIA_WEBUI_URL`). A test keeps `tauri://` origins refused.
  - **clodia-cli.** Its routes are pinned by a test of the front door table.
  - **Not included:** opening the window without the login screen. A person's session token is signed with their own key, so the "owner token" planned in #751 would widen the trust model; it is #799.

## 0.16.0 · 2026-12-06

- **The gateway's internal routes leave the public port: part 1 of clodia-platform#751.**
  - **Gateway split.** With `CLODIA_GATEWAY_INTERNAL_SOCKET` set (the desktop app), the gateway runs two servers in one event loop.
    - **TCP port, public:** only `/mcp`, `/tools/*`, `/proxy/token`, `/clodia/delegations*` and `/health`.
    - **Unix socket, 0600 in a 0700 directory:** the 107 `/internal/*` routes, which the orchestrator uses.
    - A spawn can no longer reach any internal route over TCP, and `internal_auth` stays as the second check.
  - **Orchestrator.** `gateway_internal` is the only way to the internal routes: a `requests` session or an httpx client bound to the socket. Without a socket, tests and dev get the plain TCP base and `requests` itself.
    - **Callers moved:** topics, PDP, providers, RAG, mail courier, audit, PKI mint, native consent, observe, gate, imagegen, git and the rest.
    - **Guard:** a test fails on a new direct call or on a module deriving the gateway from `CLODIA_TOOLS_MCP_URL`.
  - **Socket path.** The app passes it to both backends: `<data>/run/gw.sock`, or a private temporary directory when that path is too long for a unix socket.
  - **Found on the way:** the `observe` handlers (egress whitelist, observations) called the gateway synchronously on the event loop, the class of the 4 Dec deadlock. They now run in a thread.

## 0.15.0 · 2026-12-06

- **`~/ClodiaShared` is a native folder: part 4 of clodia-platform#750, which closes it.**
  - **Where it is:** in the desktop app the topics' shared folder (`_shared-local/…`) is the person's own `~/ClodiaShared`, outside the topics store. `local_shared_dir` in `gateway/state/settings.json` moves it.
  - **What the person sees:** a file put there from the Finder is listed by the topic bound to it.
  - **Containment:** a `../` path out of the folder is refused, and so is a link out of both the store and the folder.
  - **Modes:** files 0644, directories 0755, owned by the person. The rest of the store stays 0600/0700.
  - **Creation:** the gateway creates the folder at start.
  - **Tests:** the suite runs with a sandboxed `HOME`, so no test can touch the real folder.

## 0.14.0 · 2026-12-06

- **The orchestrator reads its data from the app's layout too: part 3 of clodia-platform#750.**
  - **`config.data_path(rel)`:** goes through the shared `paths.legacy` map. `agents` becomes `seeds/`, secrets and PKI go under `gateway/`, packs, plugins and logs to their own directories, and the rest to `agents/` (the orchestrator's state). The orchestrator and the gateway therefore always find the same files.
  - **Direct readers moved:** trifecta reset, presence, channel bindings and transfers.
  - **No developer paths:** the profile logo resolves inside the layout. The seedless kinds (ada, looper) use the code as their working directory, and every kind keeps its chats in `agents/sessions/<kind>`. Nothing points at `/Users/erreclaudea` any more.
  - **Spawn guards:** `file_guard` protects the whole `gateway/` subtree, and the bundle is `CLODIA_BUNDLE_ROOT`. `boundary_check` guards the vault, the topics store and the seeds where they now are. The content-store hardening resolves each store through `data_path`; before, it would have touched the wrong directories.
  - **CI guard:** `scripts/check_no_container_paths.py` (run by the scripts tests of the check-versions job) fails when `/datadir`, `/gateway-state`, `/shared`, the `/clodia` mount, `/platform-src` or a developer home appears in backend code.
  - **No interim roots:** the app no longer passes them to the native backends, and the test sandbox drops the container variables. Both backends run on `CLODIA_HOME` alone.

## 0.13.0 · 2026-12-06

- **The gateway reads its data from the app's layout: part 2 of clodia-platform#750.**
  - **No container paths left in the gateway.**
    - Every former read of `CLODIA_DATA`, `CLODIA_TOOLS_STATE_DIR`, `CLODIA_VAULT_DIR`, `CLODIA_SECRETS_DIR`, `CLODIA_PKI_*`, `CLODIA_CA_CRT`, `CLODIA_TOPICS_ROOT`, `CLODIA_SPAWNS_ROOT` and `CLODIA_SHARED_ROOT`, and every `/datadir` default, goes through `clodia_common.paths`.
    - **Where things live:** vault, topics store, state, secrets and public PKI under `gateway/`; seeds in `seeds/`; packs and plugins at the root; transfers in `transfers/`; logs in `logs/`.
    - **Old relative paths** go through the shared `legacy()` map. The instance records of the datastores keep their relative form and stay valid after #758.
  - **Decision state:** it lives in `gateway/state/`, created at 0700 level by level. The container-era migration between a shared datadir and a gateway-only state volume (#80) is removed.
  - **Pack MCP servers:** they receive `CLODIA_HOME` instead of `CLODIA_DATA`.
  - **Tests:**
    - every test sets `CLODIA_HOME`;
    - the #545 guard now fails on any container path in the gateway's code;
    - the suite never touches the real `~/ClodiaShared`.
  - **What still waits:** the orchestrator keeps its old paths until part 3. Until then the native backends still get the interim roots under `<data>/backend`.

## 0.12.2 · 2026-12-04

- **The courier's mail post now reads (owner's format):**
  ```
  📧 Mittente: …
  Oggetto: …
  Sintesi: …
  Allegati: …
  ```
  - Each element is its own paragraph. The web UI used to join the old lines into one block.
  - The summary covers the text and, separately, the attachments, from their names.
  - An unauthenticated sender carries «⚠️ NON autenticato» on the Mittente line.
  - **Removed from the post:** date, recipient, file paths and the mailbox id. The mail's text, the `.eml` and the attachments are still saved in the topic as before.

## 0.12.1 · 2026-12-04

- **The deadlock between the gateway and the agent-server that took terra down is fixed** (clodia-platform#798).
  - **Cause:** both servers called each other with synchronous HTTP on their event loops. The gateway read a job record from the agent-server (15 s timeout) while the agent-server's `/api/gate/pending`, polled by the web UI, waited on the gateway.
  - **Gateway:** the job read now times out after 3 s, and the cache lives 10 s. On the loop, a record known for less than a minute is served and refreshed in a thread; an older one is read live and still fails closed.
  - **agent-server:** the gate routes call the gateway from a thread.

## 0.12.0 · 2026-12-03

- **One data root for the native app: part 1 of clodia-platform#750.**
  - **`clodia_common.paths`** holds the layout of ADR 0001 §8 under `CLODIA_HOME`: `gateway/` (vault, topics store, state, secrets, public PKI), `plugins/`, `packs/`, `agents/` (orchestrator state), `seeds/`, `spawns/`, `transfers/`, `logs/`, `rag/`, `run/`, `cache/`.
    - Without `CLODIA_HOME`, every accessor raises.
    - **`legacy(rel)`** maps a path of the old container datadir to its new place. It is one table for both backends, and the migration of terra (#758) will copy along it.
  - **At start, both backends create the layout** (0700, umask 077) and refuse to run when `CLODIA_HOME` is missing or a symlink, or when `gateway/` is not this user's or not 0700. A refused start exits 78, which the app shows and does not restart.
  - **The app passes `CLODIA_HOME` and `CLODIA_BUNDLE_ROOT`** to the native backends.
  - `docs/data-ownership.md` describes each subtree, its writer and its readers.
  - **terra stays on its containers until #758** (owner's decision): `switch.sh` refuses a release with this layout.
  - The call sites move to `paths` in the next parts. Until then the native backends still read the interim roots under `<data>/backend`.

## 0.11.0 · 2026-12-03

- **The app can run the backends itself: native mode, part 2 of clodia-platform#749.**
  - **How to turn it on:** `mode = "native"` under `[backend]` in `app.toml`, which `install.sh --native` writes. The app no longer needs the Docker stack: it starts the gateway and the orchestrator from the source checkout (`[native] source_dir`), each with its `uv` environment.
  - **How they start:**
    - free ports on 127.0.0.1 only, one process group each;
    - the gateway first, then the orchestrator once the gateway's new `GET /health` answers.
  - **When one stops:**
    - a crash restarts it after 1, 2, 4… seconds, capped at 60;
    - after 5 crashes in 5 minutes it stays down, and the window shows the error with the last 50 lines of its log;
    - exit 98 retries on a new port, exit 78 (fatal configuration) is not restarted, and exit 75 from the gateway runs the restore swap of #761.
  - **App menu:**
    - **Restart Backends** waits for the turns in flight (`/app/inflight`) before restarting;
    - **Open at Login** registers a LaunchAgent.
  - **Quitting** stops both backends and the agents they started.
  - **After sleep:** the app notices that the Mac slept and calls `/app/wake`.
  - **Logs:** `logs/{gateway,orchestrator,app}.log`, 10 MB × 5.
  - **Installer:** `install.sh --native` syncs both environments, and updates keep them.
  - **Data:** until #750 a native install keeps its data in `<data>/backend/` and starts empty. Moving terra into it is #758.
  - **Verification:** a live test (`CLODIA_LIVE_SOURCE`, ignored by default) ran the real backends under the supervisor. Both listened on loopback only, and after a `kill -9` the orchestrator came back.

## 0.10.0 · 2026-12-03

- **Phase 1 starts: the backends are ready to run natively, part 1 of clodia-platform#749.**
  - **A chat gone cold keeps its context.** When a chat is reaped at the idle TTL, the app restarts, or a session recovers (credential refresh, tool changes, a failed turn), the first turn of the new CLI now carries the chat's earlier messages in a `<prior_conversation>` block.
    - The block holds the newest messages within `CLODIA_REHYDRATE_MAX_CHARS` (default 24000), each capped at 4000 characters.
    - The history file still records only what the person wrote.
    - Before this change the reopened chat had forgotten everything. A test reproduces the loss on the old code.
  - **`common/` (`clodia-common`):** a package shared by the gateway and the orchestrator, installed as a path dependency of both. It holds the **OS layer** (`clodia_common.oslayer`, on psutil): process listing, trees, killing, the processes of a uid, listeners, and the socket tables.
    - **It fails closed.** When the platform or its permissions do not allow an answer, it raises `OSLayerUnsupported` instead of returning an empty result.
    - **Ported call sites:** the runtime reaper, the cleanup of a sandbox uid, and the pack services' zombie reaping, leftover kill and exposure checks.
      - The `/proc` readers are gone from both backends.
      - An unreadable table now counts as exposed. A service whose uid cannot be listed does not start. A sandbox uid that cannot be cleaned is not handed out again.
  - **Native start:**
    - `CLODIA_ISOLATION_SELFCHECK=native` starts the gateway without the uid probe, and logs that phase 1 has no per-process sandbox (ADR §4);
    - `CLODIA_ORCH_PORT` sets the orchestrator's port;
    - `BASE_PATH` includes `/opt/homebrew/bin` on macOS.
  - **Desktop app control routes:** `GET /app/inflight` (turns running) and `POST /app/wake` (lease renewal and scheduler catch-up after sleep).
    - Both answer only with the per-launch `X-Clodia-App-Secret` header; without it they return 404.
  - **terra bridge:** the gateway image now builds from the repository root (with `gateway.Dockerfile.dockerignore`), and the orchestrator's entrypoint copies `clodia_common` next to the code.
  - The Rust supervisor that starts these backends from the app is part 2.

## 0.9.2 · 2026-12-03

- **A lighter topic page** (clodia-platform#795).
  - The sidebar keeps only the artifacts.
  - **Trigger** is a right-edge tab (⏰).
  - **Meta** opens from 👇 next to 📭, and now carries the channel's **rules** with their editor, moved out of Strumenti.
  - «In ascolto» and «Strumenti» leave the sidebar; they stay reachable through the chips, 🔌, `/listen` and `/tools`.

## 0.9.1 · 2026-12-03

- **Confirmations work in the desktop app** (clodia-platform#794). In the Tauri window the browser's `confirm()` shows nothing and answers «no», so «Scollega» in the 🔌 popup, revoking MCPs and delegations, the trigger and rule removals, stopping a source, the Tools page's removals, deleting a skill and «Reset contesto» did nothing.
  - These 12 questions now open the app's own dialog (`askConfirm()`, one `ConfirmHost` in the layout).
  - A guard keeps `confirm`/`alert`/`prompt` out.

## 0.9.0 · 2026-12-03

- **Mailbox service and topic mailbox; the Email capability is gone** (clodia-platform#791, owner's model).
  - **Topic mailbox** (the room's address, 📭): always receiving, from anyone. Unchanged.
  - **Mailbox service:** a connected mailbox (`mailbox:<account>`) is read by the courier for the room's subscribed contacts, and the mail lands in the topic as before (`local/mailbox/`, attachments in `files/`). It is **receive-only**: it sends only after its «Invio» opt-in is switched on (`send: true`, action `mailbox_send`).
  - **Subscribed contacts:** one list per room, in both directions (the room's `mailfrom:` and `mailto:` entries together).
    - A contact may be written to without asking; any other address opens the approval.
    - A domain contact (`*@dominio.it`) only receives.
  - **Courier:** reads only the connected mailboxes and the room's own address. Global mailboxes no longer deliver to rooms, and legacy `inbox:` entries no longer make rows.
  - **Migration at the gateway's first boot (once):**
    - `email` leaves every room;
    - every mailbox becomes receive-only, so sending has to be switched back on where needed;
    - legacy `outbox:` entries are removed.
  - **Web:**
    - the ✉️ popup shows the connected mailboxes, each with its «Invio» switch, and the «Contatti sottoscritti» list;
    - in Strumenti, each mailbox card shows its switch and the contacts appear once;
    - there is no Email card or chip.

## 0.8.7 · 2026-12-03

- **The Email chip opens the room's senders and recipients** (clodia-platform#790). A room with no connected mailbox has only the room-wide Email capability. Its chip opened «Connetti»; now it opens the same mail lists as the ✉️ mailbox chips, with the same icon.

## 0.8.6 · 2026-12-02

- **base-pack now updates from clodia-app** (clodia-platform#789). Its upstream was still clodia-logic (7.54.0), so on terra Update found nothing newer and the Segretario stayed on opencode, now quarantined, with no provider.
  - A first-party pack's update source is the one the running code declares.
  - google-pack stays on clodia-logic, where its gateway component is pinned.

## 0.8.5 · 2026-12-02

- **terra bridge** (clodia-platform#788): `packaging/terra/` runs clodia-app's backend in terra's compose stack until phase 1. Containers, volumes and data stay; the agent-server clones clodia-app at a release tag (`orchestrator/`, dependencies from `uv.lock`), and clodia-tools and webui are built from `gateway/` and `web/`.
  - `switch.sh` switches, moves to another release, shows the status or rolls back (the previous images are kept). It is run as the owner of the containers.
  - `test_switch.sh` and shellcheck run in CI.

## 0.8.4 · 2026-12-02

- **Agents see the exact names of the room's databases** (clodia-platform#787). An agent had guessed a datastore's name and read the refusal as a missing permission.
  - **Turn preamble:** the DATI IMPORTATI section names every import to every participant, as the gateway decides since #653. Before, it read the per-agent grants, which are always empty now, and hid every datastore. The example uses `query=`, not `sql=`.
  - **Gateway:** a name that is not imported, or is unknown, gets back «importati qui (usa il nome esatto): …», limited to the call's room.
  - **`datastore.read`/`write`:** the parameter description points to the preamble.

## 0.8.3 · 2026-12-01

- **A RAG collection's chip opens its analytics** (clodia-platform#786).
  - Imported collection: documents, files, chunks (total and per document), last ingestion, breakdown by state and provenance, and the documents largest first. Read through the room, so a participant sees only what the room imports.
  - The topic's own index: its indexing status (files indexed out of expected, last pass, messages since when).
  - The popup title of the web chip now reads «Web: fonti».

## 0.8.2 · 2026-12-01

- **A link in a message asks «Da dove viene?» like attachments** (clodia-platform#785). At send, the owner or an admin is asked about the web links the channel's Fonti don't cover:
  - «Fonte che conosco»: the site goes into the channel's Fonti, then the message is sent;
  - «Fonte esterna»: the message is sent and that site is not asked about again in the room;
  - Annulla: the draft stays.
- The dialog is now one component, `ProvenanceDialog`, for files and links.

## 0.8.1 · 2026-12-01

- **Web MCP: only the sources** (clodia-platform#782): the room's web lists keep «Fonti» and drop «Destinazioni». The web MCP reads, so there are no sites to authorise for writing. This applies to the composer chip popup and the Strumenti card; room entries already stored are left untouched.
- **«Autorizza tutti»** on the web sources: one click adds `https:*` (the whole web, read-only). The button hides once `https:*` is in the list. Only the owner or an admin sees it.

## 0.8.0 · 2026-12-01

- **opencode is quarantined** (clodia-platform#781):
  - `providers.QUARANTINED_SDKS = {"opencode"}`;
  - the providers it runs (scaleway, generic-openai) are left out of every selection as if paused: preferred, per tier, manual override, and the re-check of a live session;
  - resuming them does not lift the quarantine;
  - the agent card's options carry `quarantined`.
- **The Segretario runs Haiku on Claude Team and AWS Bedrock EU** (base-pack 7.55.0). It used to run gemma on Scaleway through opencode.

## 0.7.1 · 2026-12-01

- **The sidebar's «Dati» section is gone** (clodia-platform#780). Its functions now live elsewhere:
  - imports: 🔌 Connetti and the composer chips;
  - a DM's tier: the header's tier button;
  - «Indicizza nel RAG»: the room header, next to 📭.
- The RAG toggle is a `RAG` pill in the room header (`TopicIndexToggle`):
  - it shows on, off, working (with progress) or ⚠ failed; a click on ⚠ retries;
  - the tooltip gives the full status;
  - the owner or an admin switches it, and switching off asks first;
  - everyone else sees the state only.
- `TopicDataPanel` is now only the `/data` command's body, without the toggle.

## 0.7.0 · 2026-11-30

- **Connection chips open their own popup** (clodia-platform#779). Clicking a chip in the composer opens:
  - ✉️ a mailbox: its lists, as before;
  - the web: the room's sources (ingress) and destinations (egress), with add and remove;
  - Google Workspace: the room's linked Drive folders, with add (URL, `gdrive:folder/` or id) and remove;
  - an MCP whose verbs act on a resource (transitive): its resources, with add and remove;
  - an MCP whose verbs act on no resource (intransitive): its methods, each set to Consenti / Chiedi / Disabilita.
  - Only the owner or an admin edits; anyone else sees the popup read-only.
- Gateway:
  - a room stores per-method overrides (`meta.tools.mcp.<id>.verbs`, `ask` or `deny`);
  - the overrides compile to room tuples. Disabilita hides the verb; Chiedi asks every time;
  - new action `set_verb` on the room tools route, let through by the orchestrator;
  - the MCP catalogue gives each verb's description and whether it is transitive;
  - the room tools response lists the linked Drive folders with their mount.
- The web, email and WhatsApp list definitions moved to `web/src/lib/roomLists.js`, shared by the Strumenti panel and the popups.

## 0.6.3 · 2026-11-30

- **Room header** (clodia-platform#745): 📭 next to the trifecta badge copies the channel's inbox
  address.
  - It is greyed out with an explanation when the colony mailbox is not configured.
  - The copy helper is shared with «In ascolto» (`web/src/lib/clipboard.js`).
  - The address is loaded once per room, not on every poll.

## 0.6.2 · 2026-11-30

- Topic tabs (clodia-platform#778):
  - font scale (Aa+/−) and theme are global, so a change in Home reaches every open tab;
  - the help tab is back on the right.

## 0.6.1 · 2026-11-30

- App: the window tabbing identifier is macOS-only; the Linux and Windows builds compile again
  (#777).

## 0.6.0 · 2026-11-30

- **Topic tabs** (clodia-platform#777, owner request):
  - opening a topic's chat, from anywhere in the UI, opens a dedicated tab without the navbar,
    reused per topic;
  - in the desktop app the main window is **Home**, and on macOS topics open as native tabs
    next to it;
  - in a browser they are named browser tabs;
  - links go through `web/src/lib/topicTab.js`, and the `check-topic-tab` guard keeps it that
    way.
## 0.5.8 · 2026-11-30

- Installer fixes (clodia-platform#776):
  - `install.sh --help` works when piped through curl;
  - `clodia-app update` explains when there is no release tag, instead of exiting silently;
  - `clodia-app update` fetches from `CLODIA_APP_REPO` (the install's source), not from a stale
    origin.

## 0.5.7 · 2026-11-30

- CI Windows: the orchestrator baseline gets the 2% margin #748 uses for macOS (826 measured,
  825 on the next run, floor 809).

## 0.5.6 · 2026-11-30

- CI on Windows (until #774):
  - the orchestrator suite is held to the measured baseline (`ci/windows-baseline.json`:
    826 passed);
  - the gateway suite, which hangs there, is informational.

## 0.5.5 · 2026-11-30

- `.gitattributes`: LF line endings on every OS, so the web guards and the tests read the
  same sources on Windows runners.

## 0.5.4 · 2026-11-30

- CI fixes found by the first hosted run:
  - the web guards build paths with `fileURLToPath` (Windows paths);
  - `run_suite.py` prints UTF-8 on any console;
  - on Linux the interpreter and the uv environments live under `/opt`, so that the real uid
    sandbox test (#577) can read them;
  - gitleaks ignores the RAG tokenizer hash.

## 0.5.3 · 2026-11-30

- Orchestrator: `test_640_pack_service_code` no longer collides on directory names under some
  hash seeds (a flaky test found during the #773 review).

## 0.5.2 · 2026-11-30

- CI: `macos-14` runners are retired on GitHub; the macOS jobs run on `macos-15`.

## 0.5.1 · 2026-11-30

- `clodia-app` looks for the app in `CLODIA_APP_DIRS` (default `/Applications` and
  `~/Applications`). The installer tests no longer depend on whether Clodia is installed on the
  machine running them (clodia-platform#756).

## 0.5.0 · 2026-11-30

- **Build and install on macOS** (clodia-platform#756):
  - `packaging/macos/install.sh` checks the toolchain first, builds a release or a given ref,
    and installs `Clodia.app` atomically (ad-hoc signed, no Gatekeeper prompt);
  - it seeds `app.toml` once and installs the `clodia-app` command (`update`, `version`,
    `uninstall`);
  - "Check for Updates…" in the app menu runs the update;
  - the bundle identifier is now `io.github.r-clodia.clodia`;
  - CI runs the installer tests, shellcheck, and an end-to-end install on macOS.

## 0.4.0 · 2026-11-30

- **Desktop app, phase 0** (clodia-platform#755): `app/`, a Tauri v2 app that opens clodia-web
  in a native window.
  - **Front door:** its Rust process serves the embedded web build on `127.0.0.1:7842` and
    proxies to today's agent-server and clodia-tools. It keeps the vite proxy and ingress
    routes, `htmlBypass`, streamed SSE, the 100 MiB limit and the DNS-rebinding guard.
  - **Remote backend:** reached through a supervised SSH tunnel.
  - **Configuration:** in `app.toml`; logs in `logs/frontdoor.log`.
  - **CI:** the `app` job runs on Linux, macOS and Windows.

## 0.3.1 · 2026-11-30

- Verify native tool names against the Claude CLI bundled with the locked SDK
  and quarantine REPL while that CLI reports it as unavailable (clodia-platform#773).

## 0.3.0 · 2026-11-30

- Lock backend dependencies with uv, pin the Claude SDK and build toolchains,
  and verify that CI and the web build use the declared versions (clodia-platform#773).

## 0.2.0 · 2026-11-29

- **The permission callback is wired on every Claude session** (clodia-platform#770). This
  holds whatever the uid and whatever mode the seed declares. `bypassPermissions` never
  reaches the CLI, and opening a client without the callback raises before any process
  starts. Only gateway verbs may be pre-approved in `allowed_tools`.
- **A spawn's environment is built by allowlist**
  (`orchestrator/server/sdk_runtime/spawn_env_allowlist.json`) for claude, codex and
  opencode:
  - nothing else of the orchestrator's environment survives;
  - `HOME` is the spawn's own directory;
  - `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` is always set.

## 0.1.3 · 2026-11-29

- AGENTS.md: the local workflow excludes GitHub only; package registries and tool
  downloads are allowed.

## 0.1.2 · 2026-11-29

- AGENTS.md: agents whose session runs as `davide` read the Trello credentials from
  `CLODIA_SECRETS_DIR=/Users/erreclaudea/erre-claudia/secrets` instead of switching user.

## 0.1.1 · 2026-11-29

- Local workflow for the development agents (AGENTS.md):
  - a shared bare repository on the Mac (`/Users/Shared/clodia-dev/clodia-app.git`) plays the
    role of the remote, and branches play the role of PRs;
  - the reviewer merges and publishes to GitHub;
  - `scripts/board.py` no longer calls GitHub;
  - `scripts/export_issues.py` keeps a local copy of the epic's issues.

## 0.1.0 · 2026-11-29

- One repository for the core of Clodia (clodia-platform#748, epic #759):
  - `gateway/` ← [clodia-tools](https://github.com/r-clodia/clodia-tools) @ `7bcda809a9da`, version 2.200.0;
  - `orchestrator/` ← [clodia-logic](https://github.com/r-clodia/clodia-logic) @ `b15980893c12`, version 6.383.1;
  - `web/` ← [clodia-web](https://github.com/r-clodia/clodia-web) @ `13c8f7f09b5e`, version 0.274.0.
- Full history kept by subtree merge. The old tags are imported with the prefixes `tools-`,
  `logic-` and `web-`.
- The component versions stay frozen at the values above. From now on only `VERSION` changes.
