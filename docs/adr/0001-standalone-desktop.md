# ADR 0001 · Clodia as a standalone desktop app

| | |
|---|---|
| **Status** | Proposed, 29 Nov 2026. It becomes *Accepted* when the owner approves the pull request that adds it. |
| **Issue** | [clodia-platform#747](https://github.com/r-clodia/clodia-platform/issues/747), epic [#759](https://github.com/r-clodia/clodia-platform/issues/759) |
| **Supersedes** | The process model in the body of #747 and #749, and the comments of 29 Nov 2026 on #747, #749 and #759 that proposed a fixed pool of slot uids. |

> **On the Italian in this page.** Everything in this repository is written in English. The
> passages between «guillemets» are the owner's own words, in the language they were said, at
> the moment a question was settled. The surrounding sentence says what each one settled.

---

## 1 · Context

Today the core of Clodia is three modules in three Docker containers, each with its own
repository and release:

- **clodia-tools** is the MCP gateway;
- **clodia-logic** is the agent orchestrator;
- **clodia-web** is the web UI.

They run on two Mac minis, terra and venere. Both run macOS with OrbStack, so every Linux
isolation mechanism in the code (`setpriv`, `prctl`, `/proc` scans, Docker networks) runs only
inside a VM. No production host has ever run Linux natively.

Epic #759 first planned one natively installed **server** with isolation by operating-system
uid. A feasibility review of the code, done on 29 Nov 2026 and cited by file and line throughout this ADR, found two
problems:

- the plan needed a root process that this ADR removes;
- several features had no path in it: subscription login, pack install from the UI, backup,
  the local shared folder and drawio.

Then the owner redefined the product. The app is to be seen as «un client di posta e di
produttività altamente agentificato, piuttosto che come un servizio online da tenere sempre
attivo». It runs only while the computer is on, and «ognuno sul proprio computer».

This ADR records the architecture for that product. The design questions were settled one by
one with the owner on 29 Nov 2026, and each section names the question it settles (Q1–Q23).

## 2 · Decisions at a glance

| # | Topic | Decision |
|---|---|---|
| Q1 | Phasing | Phase 0: a desktop shell around clodia-web, talking to today's backend. Phase 1: the orchestrator and the gateway go native together. Phase 2: full isolation. |
| Q2 | Platforms | macOS is the reference platform and Windows follows. Linux runs in CI only. |
| Q2b | Product | One person per install, on their own computer, running while it is on. Isolation comes from **one OS sandbox per process**, under the person's own account. There are no extra system users. |
| Q3 | Runtimes | Claude only, through `claude-agent-sdk` pinned exactly. codex and opencode come back after phase 2. |
| Q4 | Model access | API key, Amazon Bedrock and Anthropic subscription login. The person enables the subscription login explicitly, with a personal-use notice. |
| Q5 | Front door | The front door runs inside the Tauri process, on one port (7842, loopback by default). It serves the public API only. |
| Q6 | Tokens | The CA and token minting move to the gateway. Each token is bound to one spawn and is short-lived. |
| Q6b | Multi-user | Off by default, with no login. It comes back when remote access is enabled. |
| Q7 | Spawn → gateway | HTTP on loopback with the spawn's token. The sandbox allows only the internal ports. |
| Q8 | Concurrency | No cap on live spawns, as today. |
| Q9 | Shared state | Seed memory is direct, for that seed's spawns only. `agency-shared` goes through the gateway. |
| Q10 | Transcripts | The orchestrator harvests them as today. |
| Q10b | Orchestrator vs gateway | The orchestrator runs in a sandbox of its own. The gateway is a separate signed executable, the only holder of credentials. |
| Q11 | Vault | Encrypted, and unlocked automatically through the OS keystore. Touch ID / Windows Hello is optional. A recovery key exists. |
| Q12 | Backup | The gateway runs restic over all app data, after a consistent SQLite snapshot. |
| Q13 | Network | Only the gateway reaches the internet. Everything else goes through the model proxy or the egress proxy, with egress policy per seed. |
| Q14 | Model proxy | Inside the gateway, on its own port, with usage accounting. |
| Q15 | Egress proxy | A separate sandboxed process with no credentials. |
| Q16–17 | Packs | Pack services are removed. Each backend runs in its own sandbox, with one `uv` environment per pack. |
| Q18 | RAG, diagrams | Built-in RAG on SQLite plus `sqlite-vec` with a local ONNX model, and remote RAG servers optional. drawio-mcp runs as a Node pack backend, not a container (§19). |
| Q19 | macOS sandbox | `sandbox-exec`, behind a portable isolation interface. |
| Q20 | Permissions | `can_use_tool` is always wired, and `bypassPermissions` is never used without it. The sandbox is a second, independent layer. |
| Q21 | Distribution | Source on GitHub, with one build-and-install script. A local signing certificate keeps the gateway's identity stable. A turnkey install is a professional service. |
| Q22 | Dependencies | Everything is locked, with one file for the critical versions. |
| Q23 | Migration | Each instance moves to a personal install, via a dry run and a one-week rollback window. |

## 3 · Product shape (Q2, Q2b, Q6b, Q8)

- **One person per install.** The person who opens the app is its owner. There is no login.
  The Tauri window authenticates to the front door with a secret generated at every launch.
- **It runs while the computer is on.** The processes start with the app, or at login if the
  person chooses that, and stop with it.
  - Scheduled jobs and backups run only while the app is open. A run missed while the app was
    closed is caught up shortly after start.
  - After sleep, spawn tokens are renewed transparently instead of failing the chat.
- **Remote access is optional.** When the person enables it, the front door also listens on a
  chosen interface, such as the LAN or Tailscale. Remote clients then authenticate with a
  certificate from the gateway's CA, with today's certificate requests and admin state.
  - Agents and seeds keep their PKI identities either way.
  - People reached by email in a room are not users and are unaffected.
- **Collaboration between people** uses the channels Clodia already has, such as email and the
  courier, the way two mail clients collaborate. Syncing rooms between installs is out of scope.
- **Live spawns are not capped (Q8).** One CLI process lives per active chat until the idle TTL,
  as today.

## 4 · Platforms and phases (Q1, Q2)

**Platforms.**
- **macOS** is the reference platform. Every design decision is made for it first.
- **Windows** is a release platform one step behind. It runs in CI from phase 0, so that no
  macOS-only assumption, such as paths, signals or permissions, enters the code. Its installer
  and native isolation follow once phase 1 is stable on macOS.
- **Linux** runs the test suites in CI only. No installer is planned yet.
- **WSL2 is rejected** as the Windows route. It would put the app back inside a Linux VM, the
  situation this epic leaves.

**Phases.**

| Phase | Content | Rollback |
|---|---|---|
| **0** | A Tauri app embedding clodia-web. Its Rust process is the front door (§5) and proxies to today's agent-server and clodia-tools, still in containers. It replaces the `webui` container. The compose `ingress` stays as the bridge (the agent-server publishes no port), reached from the owner's Mac over an SSH tunnel; it goes away in phase 1. The new repo gets CI, versioning and the build script. | Start the two containers again. |
| **1** | The orchestrator and the gateway become native **together**, as processes of the app. Both moves are required: today they share files through Docker volumes (seeds, `plugins/`, transfers, channel bindings), and splitting them across the VM boundary would bring back #554. This phase also covers tokens (§6), the vault (§10), dependency locks (§13), the `can_use_tool` fix (§7) and migration (§14). | Compose stack kept stopped, for one week (§14). |
| **2** | Full isolation: per-process sandboxes for spawns, the orchestrator and pack backends; the model proxy; the egress proxy; per-seed egress policy; the isolation suite as a required check. Windows isolation follows the macOS one. | Feature flags per sandbox layer. |

Phase 1 runs every spawn under the person's account **without** a per-spawn sandbox, which is
the level of today's terra with `CLODIA_MCP_SANDBOX=off` (#746). This is an accepted,
temporary risk, closed by phase 2.

## 5 · Process model (Q5, Q7, Q10b, Q14, Q15)

```
            Tauri window (clodia-web build)      clodia-cli, other UIs, external MCP clients
                        │ per-launch secret                │ loopback (or LAN/Tailscale if enabled)
                        ▼                                  ▼
            ┌──────────────────────────────────────────────────────┐
            │  app process (Rust, Tauri)                           │
            │  · front door on :7842 — public API only             │
            │  · starts, watches and stops every other process     │
            └───────┬─────────────────────────────┬────────────────┘
          /api /clodia /topics /gate        /tools /mcp
                    ▼                             ▼
          ┌───────────────────┐  internal API  ┌───────────────────────────┐
          │ orchestrator      │ ─────────────► │ gateway  (signed binary)  │
          │ (sandboxed)       │  local channel │ · data, vault, CA, audit  │
          │ no credentials,   │ ◄───────────── │ · MCP server              │
          │ no internet       │                │ · model proxy  (own port) │──► model API
          └────────┬──────────┘                │ · only process online     │──► Google, IMAP…
                   │ SDK over stdio            └──────▲───────────▲────────┘
          ┌────────▼──────────┐   MCP over HTTP       │           │
          │ spawn (sandboxed) │ ──── + spawn token ───┘           │ pack backends (sandboxed,
          │ own scratch only  │ ──── model calls → model proxy    │  stdio, one per pack/instance)
          └────────┬──────────┘                                   │
                   │ web fetch / curl                             │
          ┌────────▼──────────┐  policy + log                     │
          │ egress proxy      │ ◄─────────────────────────────────┘
          │ (sandboxed, no    │ ──► internet (per-seed policy)
          │  credentials)     │
          └───────────────────┘
```

| Process | Language | Trust | Sandbox | Internet |
|---|---|---|---|---|
| App / front door | Rust | trusted | none | no (serves loopback) |
| Gateway | Python, separate signed executable | **trust anchor** | none | **yes**, with the application whitelist of today's `egress.py` |
| Orchestrator (agents) | Python | semi-trusted, since it handles untrusted content | yes (§7) | no |
| Spawn | Claude CLI bundled in the SDK | untrusted | yes, one per spawn | no; it goes through the model proxy and the egress proxy |
| Pack backend | Python or Node | untrusted | yes, one per pack/instance | no; it goes through the egress proxy |
| Egress proxy | Python | exposed | yes | yes, by policy |

**Channels.**
- **Public API.** The front door on `127.0.0.1:7842` routes `/api`, `/clodia`, `/topics`,
  `/gate` and `/auth` to the orchestrator, and `/tools`, `/mcp` and `/proxy/token` to the
  gateway. It keeps today's Accept-header split for paths that are both SPA routes and APIs
  (`clodia-web/vite.config.ts:51-62`), streams SSE unbuffered, and holds the `/tools` UI token
  that the vite proxy holds today. Port 7842 stays so that clodia-cli keeps working unchanged.
- **Internal API (`/internal/*`).** It runs between the orchestrator and the gateway, over a
  local channel the front door never routes: a unix socket on macOS, and a named pipe or
  loopback plus token on Windows. Today these routes share the gateway's public port 7849; the
  split removes that.
- **Spawn → gateway and spawn → model proxy.** Both are HTTP on loopback, on ports the app
  picks at every launch.
  - The spawn presents its token (§6): an MCP server of type `http` with an `Authorization`
    header, and `ANTHROPIC_BASE_URL` / `ANTHROPIC_BEDROCK_BASE_URL` for the model.
  - Peer credentials are not used to identify spawns. Every process runs under the person's
    uid, so the uid does not tell spawns apart.
- **Spawn → web.** `HTTPS_PROXY` points to the egress proxy, and the sandbox blocks any other
  route out.

**Why HTTP between the processes** (owner's direction, 29 Nov 2026):
- it is what the code speaks today;
- every client involved (Claude Code, Python, browsers) speaks it;
- it is identical on macOS and Windows;
- a different UI can connect to the public API in the future;
- the orchestrator and the gateway stay two separate processes, so that a compromised
  orchestrator cannot read the vault (§7).

## 6 · Identity and tokens (Q6)

- **The gateway is the only authority.** The CA, its private key and token minting move from
  the orchestrator (`clodia-logic/server/colony/pki.py`, `sdk_runtime/session.py:2111-2131`)
  to the gateway.
  - The orchestrator asks, over the internal API, for a token for spawn *Y* of seed *Z* in
    chat *C*.
  - The gateway mints it within that seed's rules.
  - A compromised orchestrator can therefore ask, but cannot forge.
- **Tokens are bound to one spawn.** The token keeps today's `ckt1` claims (principal, chat,
  scope tier, scoped tools, clearance, execution id). It is short-lived, renewed while the spawn
  lives and revoked when it ends. The spawn reads it from a 0600 file in its own scratch, which
  no other spawn can read (§7).
- **The CA private key** lives with the vault key (§10), not in `secrets/ca/ca.key`. The
  public CA material that `whoami` needs is published by the gateway.

## 7 · Isolation (Q2b, Q10b, Q19, Q20)

**An isolation interface.** All sandboxing goes through one internal interface: *start this
executable with these paths read-only, these read-write, and these loopback ports reachable*.
- **macOS:** a generated `sandbox-exec` profile.
- **Windows (phase 2):** an AppContainer, or a restricted token plus Job Object.
  - An AppContainer cannot reach loopback without an admin-granted exemption, while every
    sandboxed process here needs two or three loopback ports.
  - The Windows choice must satisfy that constraint (§15).
- **Future:** a stronger backend, such as Apple's Containerization micro-VMs, can be added as a
  hardened mode without touching callers.

`sandbox-exec` is deprecated by Apple but works, and Chrome, Claude Code and codex use it. The
risk is accepted; the interface is the mitigation.

**Profiles.**

| Process | Read-only | Read-write | Network |
|---|---|---|---|
| Spawn | its runtime (SDK, bundled CLI), its seed's skills | its scratch; its seed's memory (Q9) | gateway MCP port, model proxy port, egress proxy port |
| Orchestrator | its code and runtime | its state (`agents/`), spawn scratch directories (to prepare them and harvest transcripts) | internal channel, model proxy port |
| Pack backend | its pack's code, its `uv` environment | its pack data, its datastore instance | egress proxy port |
| Egress proxy | its code and runtime | its log spool | internet, plus the internal channel for policy |

No sandboxed process can read the gateway's data directory or the vault key.

**Two layers, both required (Q20).**
- The sandbox decides **what a process can reach**. The SDK permission callback
  (`can_use_tool`) decides **what an agent may do with it**: the file deny list (#665),
  person-consent native tools (#570) and `Bash(...)` pattern denials.
- The code path at `clodia-logic/server/sdk_runtime/session.py:2088` passes
  `bypassPermissions` to the CLI when the orchestrator is not root, which drops the callback.
  The orchestrator is never root in this design. That path is fixed in phase 1, with a test
  that fails if a session starts with `bypassPermissions` and no callback wired.
- Claude Code's own sandbox, which covers the `Bash` tool only, may be enabled as an extra layer
  but does not replace the process sandbox.

**Protecting the gateway from the orchestrator (Q10b).** Both run under the person's account,
so file permissions alone do not separate them.
- On macOS, the orchestrator's sandbox denies the gateway's directory. The gateway is a separate
  executable with **its own code signature**, and its Keychain items are restricted to that
  signature.
- On Windows, the Credential Manager and DPAPI protect per user, not per process. The gateway
  therefore encrypts with a key kept in a directory the orchestrator's sandbox cannot read.

## 8 · Data ownership (Q9, Q10, Q12)

All data lives in one app data directory, `~/Library/Application Support/Clodia` on macOS
and `%LOCALAPPDATA%\Clodia` on Windows.

| Subtree | Written by | Read by | Notes |
|---|---|---|---|
| `gateway/` (topics store, datastores, audit, gate state, delegations, public PKI) | gateway | gateway | today `/datadir/clodia-vault`, `/gateway-state`, `audit/`, `pki/` |
| `gateway/vault` | gateway | gateway | encrypted (§10) |
| `plugins/<pack>/` and `packs/<pack>/env` | gateway (install) | gateway; that pack's backend (read-only) | the gateway downloads and installs packs (§9) |
| `agents/` (agent-state, transcripts, activity, reasoning, jobs as YAML, courier outbox, chat sessions, runtime) | orchestrator | orchestrator; the gateway for backup | |
| `seeds/<seed>/` (definition, skills) | orchestrator through the gateway's API | the orchestrator, that seed's spawns (read-only) | today the shared `clodia-agents` volume |
| `seeds/<seed>/memory/` | that seed's spawns | that seed's spawns, the orchestrator | direct file access (Q9) |
| `spawns/<id>/` (scratch) | spawn, orchestrator (setup), gateway (transfers into scratch) | that spawn, the orchestrator | the gateway is not sandboxed, so delivering files into scratch keeps working |
| `rag/` | gateway | gateway | built-in RAG (§11) |

**What changes from today.**
- `agency-shared` stops being a directory linked into every spawn (`scratch/shared`). It becomes
  gateway tools (read, write, list) with audit and rules, because it is the channel through which
  a prompt injection in one agent reaches another.
- `channel-bindings.json` and the legacy `TOPICS_ROOT` reads from the orchestrator become
  internal API calls to the gateway.
- Transcripts stay harvested by the orchestrator from `<spawn>/.claude/projects`
  (`clodia-logic/server/agents/transcripts.py`), since it can read spawn scratch.

## 9 · Network, model access and proxies (Q4, Q13, Q14, Q15)

**Who goes online.** Only the gateway connects to the internet directly. Every former outbound
path of the orchestrator moves:

| Today, from the orchestrator | Becomes |
|---|---|
| Subscription OAuth exchange (`api/providers.py:849-900`, `api/auth.py`) | the gateway runs the login and stores the token |
| Pack catalogue, install and update (`pack_catalogue.py`, `packs.py`, `pack_import.py`, `setup/external_packs.py`) | the gateway downloads and verifies; the orchestrator asks over the internal API |
| Skill import from URL (`skill_import.py`) | the gateway |
| Direct LLM calls (`oneshot_llm.py`, `responder_routing.py`) | the model proxy |
| Remote RAG servers | the gateway (§11) |

**Model access (Q4).** Three methods:
- **API key.** The default.
- **Amazon Bedrock.** The spawn runs with `ANTHROPIC_BEDROCK_BASE_URL` pointing to the model
  proxy and `CLAUDE_CODE_SKIP_BEDROCK_AUTH=1`, and the proxy signs with SigV4 using
  credentials held in the gateway.
- **Anthropic subscription login.** The person enables it explicitly, and a notice states
  personal use under Anthropic's terms. The Agent SDK documentation says: "Unless previously
  approved, Anthropic does not allow third party developers to offer claude.ai login or rate
  limits for their products, including agents built on the Claude Agent SDK." The owner's ruling:
  «lo distribuisco opensource, quindi chi vorrà fare una distribuzione commerciale chiederà
  autorizzazione, gli altri lo potranno usare per uso personale». LICENSING.md will carry the
  same notice. The token stays on the person's computer, used only by the local proxy.

**The model proxy (Q14)** lives in the gateway, on its own loopback port, as a separate module.
- It checks the spawn's token, injects the real credential and streams the response.
- It records usage per seed, chat and job, which supports an optional spend cap.
- It holds no credential the gateway does not already hold.

**The egress proxy (Q15)** is a separate process, because it needs no credential and is the
most exposed component: it parses traffic from untrusted processes and talks to arbitrary
hosts.
- It runs sandboxed, with no access to app data.
- It fetches each seed's policy from the gateway and sends its access log back.
- It is ported from today's `clodia-platform/docker/egress`.
- **Per-seed policy:** *closed* (technical destinations only), *list* (named domains) or *open
  with logging*.
- HTTPS is not decrypted, so control is by domain, outbound volume and originating spawn, not by
  content.
- This is where the trifecta is enforced for the network leg (see
  [clodia-platform docs/threat-model.md](https://github.com/r-clodia/clodia-platform/blob/main/docs/threat-model.md)).

**Web research by agents.**
- `WebSearch` runs server-side at Anthropic and travels through the model proxy.
- `WebFetch`, `curl` and pack backends that fetch go through the egress proxy.
- The gateway's own fetch tool remains available over MCP.

## 10 · Vault, recovery and backup (Q11, Q12)

**Vault.** Today it is plaintext JSON/YAML at 0600 (`clodia-tools/server/vault.py:467,480`).
It becomes encrypted at rest. The key is held in the macOS Keychain (restricted to the
gateway's signature) or, on Windows, in the gateway's protected key store (§7).
- **Unlock** is automatic at app start, through the person's OS login, like the passwords a
  browser or Mail keeps.
- **Touch ID / Windows Hello** can be required at start as an option. Once unlocked, the key
  stays in the gateway's memory while the app runs.

**Recovery key.** At first setup the app generates a recovery phrase and asks the person to
keep it. The vault key never goes into a backup. Restoring on another computer, or after losing
the OS profile, asks for the recovery phrase.

**Backup.** The gateway is not sandboxed and can read all app data. It runs restic, as today
(`clodia-tools/server/backup.py`), over the whole data directory.
- **Consistency:** every SQLite database (all gateway-side: datastores, `rag/`, usage,
  agency-shared index) is snapshotted first with the SQLite backup API.
- **Schedule:** scheduled runs happen only while the app is open; a missed run is caught up
  after start.
- **Time Machine / File History** stay enabled and complementary. The vault there is encrypted
  and its key absent. restic gives a separate, encrypted, portable backup (local disk, NAS,
  cloud) that restores across computers and across macOS and Windows.
- **Restore** is a feature of the app: choose a snapshot, give the recovery phrase, and the
  gateway puts the data back and restarts the orchestrator.

## 10b · Runtimes (Q3)

- **Phase 1 supports Claude only**, through `claude-agent-sdk` pinned to an exact version. The
  CLI that actually runs is the one bundled in the SDK (`_bundled/claude`,
  `sdk_runtime/session.py:772`), so the SDK pin is the runtime pin. Today
  `claude-agent-sdk>=0.1.0` leaves it floating.
- **codex and opencode** return after phase 2 as optional runtimes, or earlier in a phase 1b if
  a seed depends on them.
  - They resume from shared directories (`CODEX_HOME`, opencode data), and codex shares a
    ChatGPT refresh token.
  - Their return means each runtime declares what it needs (persistent directories, network,
    credentials) and the isolation interface grants exactly that.
  - Resume state becomes a per-seed persistent directory.

## 11 · Packs, RAG and diagrams (Q16–Q18)

**Pack services are removed** («elimina i servizi dei pack»).
- `clodia-tools/server/services/supervisor.py` (#515), the service part of `services/launch.py`
  and `services:` in the `pack.yaml` schema all go.
- On 29 Nov 2026, no pack in `clodia-packs` or `tomato-pack` declared a service.
- WhatsApp, which was to be a private pack service, will come back as a core courier transport
  in the gateway, next to IMAP/SMTP, implementing `clodia-logic/server/courier/transport.py`.
  The existing UI for pairing and room bindings will be connected to it then.

**Pack backends** are stdio MCP servers started by the gateway when a session needs them.
- Each runs in its own sandbox (§7).
- Each pack gets **its own `uv` environment**, plus its own Node prefix when it needs one.
  Backends no longer import the gateway's site-packages
  (`clodia-tools/server/tools/pack_runtime.py:186-201`), because the gateway is a frozen, signed
  executable.
- When one backend must serve datastore instances with different rights, the gateway starts
  **one process per (pack, instance)**, each sandboxed to its instance. This replaces the
  per-call gid grant (`clodia-tools/server/mcp_sandbox.py:353-370`), which needs root.
- #746 disappears by construction: the sandbox explicitly grants a backend read access to its
  own code.

**RAG.**
- **Built in:** SQLite with `sqlite-vec`, and embeddings from a small multilingual ONNX model
  run with onnxruntime. There is no PyTorch, no Postgres and no extra server. The model is
  downloaded when RAG is first enabled.
- **Remote:** the owner asked to keep «la possibilità che il client si possa collegare a rag
  remoti». One or more remote `rag-search` servers can be configured, even one per database.
  Their credentials live in the vault and their traffic goes through the gateway. The
  orchestrator keeps today's `rag-search` interface either way.

**Diagrams.** The `drawio-mcp` container goes. The it-pack calls `search_shapes` and
`create_diagram`, which need the server's stencil index, so `drawio-mcp` runs as a Node stdio
backend of the it-pack, pinned at 1.1.1, inside the pack sandbox in phase 2 (§19).

## 12 · Front door details and other clients (Q5)

- **clodia-cli** defaults to `localhost:7842` and calls `/clodia/whoami`, `/api/agents`,
  `/topics`, `/clodia/channels/*` and `/clodia/dms`. It keeps working because the port and the
  paths stay.
- **External MCP clients** today reach `/mcp` and `/proxy/token` through nginx. The front door
  keeps those routes.
- **The OAuth callback origin** must be set by the app. `CLODIA_WEBUI_URL` and
  `CLODIA_ALLOWED_HOSTS` (`clodia-tools/server/mcp_oauth.py:551-610`) point at the front door,
  plus the remote address when remote access is on.
- **Version display.** Today `/health` reads git (`clodia-logic/server/api/health.py:25,55`).
  It reads the app's build metadata instead.
- **clodia-pwa** is retired (#657); nothing to keep.
- **The local shared folder (`ClodiaShared`)** relied on a Docker bind. Natively, it is a
  folder in the person's home that the gateway reads directly.

## 13 · Build, distribution and versions (Q21, Q22)

**Distribution.** The owner's ruling: «non voglio pagare l'abbonamento apple. Per ora lascerei
agli utenti il compito di compilarla e installarla da github. L'installer può essere fornito
come professional service».
- **Source only, for now.** One script builds and installs on macOS and on Windows.
  - It checks the toolchain: Xcode Command Line Tools, or Visual Studio Build Tools and WebView2
    on Windows; plus Rust, Node and `uv`.
  - It builds the Tauri app and installs it in Applications or Program Files.
- **Updates.** `clodia-app update` (`clodia` is clodia-cli's command), or "Check for Updates…" in the app menu, fetches the new release from GitHub,
  rebuilds and reinstalls. Data is untouched.
- **No Gatekeeper or SmartScreen prompts.** A locally built app carries no download quarantine
  mark. On Apple Silicon the linker signs ad hoc.
- **Stable gateway identity.** An ad-hoc signature changes at every build, which would break
  the Keychain restriction of §7. The install script creates a **personal code-signing
  certificate** on first install, kept in the person's Keychain and valid on that computer only,
  and signs the gateway with it at every build.
- **Turnkey install** (install, initial setup, assisted updates, optionally the client's own
  signing certificate) is a professional service delivered through `clodia-delivery`.
- **Bundled Python.** The backend ships with a standalone Python (python-build-standalone) and
  its locked dependencies, so the person installs no Python.

**Versions.**
- One semver for `clodia-app`, replacing the per-component versions (6.383.1, 2.200.0, 0.274.0)
  and the platform tags. It stays `0.x` until the first stable public release, 1.0.0. There is
  one `CHANGELOG`.
- The 23 historical tags exist under the same names in each old repository. They get a prefix
  in the merge (for example `tools-v2.200.0`, `logic-v6.383.1`).
- License: AGPL v3 plus a commercial license, as today.

**Dependencies (Q22).**
- **Python:** `pyproject.toml` plus `uv.lock`, built with `uv sync --frozen`. Python 3.12.
- **Claude:** `claude-agent-sdk` pinned exactly, and with it the bundled CLI.
- **Web and Tauri:** `package-lock.json` with `npm ci`; `Cargo.lock` with `cargo build --locked`.
- **Node 24 LTS**, needed at build time and for pack backends only, not as a runtime for Claude.
- **One versions file** holds the SDK, Python and Node versions (and codex when it returns). A CI
  guard fails if any other file declares a different one. It replaces `check-codex-pin.py`,
  which today misses `clodia-logic/docker/base.Dockerfile:3`.
- **Updates** arrive as Dependabot or Renovate PRs. Security updates go fast; others are batched.

## 14 · Migration (Q23)

Both terra and venere belong to the owner, and both move to personal installs. There are five
sources:

| Source | Destination | Conversion |
|---|---|---|
| `clodia-data` volume | app data directory | vault → encrypted (§10); CA key → keystore (§6); `agency-shared` → gateway-managed (§8) |
| `clodia-agents` volume | `seeds/` | copy |
| `clodia-transfer` volume | app data directory | copy, dropping expired transfers |
| `rag-pg` (Postgres) | built-in RAG | export documents, **re-embed** with the new model |
| `gateway-state` bind | `gateway/` | copy |

Pack environments are rebuilt, not copied.

**Procedure.**
1. `packaging/migrate/export-compose.sh` on the source host exports the stopped stack's volumes (they live inside the OrbStack VM) into one bundle; `clodia-app migrate import|verify|compare` writes the new layout on the target.
   It copies, counts and compares, after `clodia-platform/scripts/migrate-datadir-to-volume.sh`.
   It never moves or deletes the source.
2. A **dry run** on the owner's Mac with a copy of one host's data. Feature parity is checked on
   real data.
3. Migrate the hosts one at a time.
4. **Rollback:** close the app and start the compose stack, which still holds the data as of
   migration. Anything written in the new app after migration is lost, which is accepted for a
   **one-week window**. After that window the compose stack is archived.
5. Measure the volume sizes on both hosts before scheduling, since they drive the downtime and
   the re-embedding time.

## 15 · Open points to verify

Each item below is a claim not yet measured. Each has a **decision rule** in the issue that
owns it (§19), so verifying it never needs a new decision from the owner.

1. **Cold restart of a Claude chat** (phase 1). Claude never uses `--resume`; a chat closed at the
   idle TTL restarts with a fresh CLI. Verify that the conversation context is rebuilt from the
   transcripts.
2. **`WebSearch` with Bedrock** (phase 1). Server-side web search may be unavailable or differ on
   Bedrock. If so, the gateway's fetch tool and the egress path cover it.
3. **Subscription login through the proxy** (phase 2). The proxy must rewrite the auth header for
   OAuth tokens. Verify against the bundled CLI version.
4. **Windows sandbox** (phase 2). Choose AppContainer with a loopback exemption granted by an
   admin-run installer step, or a restricted token plus Job Object, under the constraint of §7.
5. **Keychain restriction with the personal certificate** (phase 1). Verify that rebuilding and
   re-signing keeps Keychain access without prompts.
6. **Orchestrator sandbox profile** (phase 2). Python needs read access to its runtime and
   compiled modules; measure the minimal profile.
7. **it-pack and drawio-mcp** (phase 1). List the tools called and confirm that the window can
   cover them.
8. **Two instances, one owner** (before §14). terra and venere both belong to the owner. Decide
   whether to merge them into one install or migrate one and archive the other.
9. **Linux-only code paths.** Replace them behind the isolation interface and a small OS layer:
   - `setpriv` (`clodia-logic/docker/agent-sandbox-exec.sh:33`);
   - `prctl` / `setresuid` (`clodia-tools/server/mcp_sandbox.py:103-118`);
   - `/proc` scans (`clodia-logic/server/sdk_runtime/session.py:911`, `process_reaper.py:53`,
     `clodia-tools/server/services/launch.py`);
   - `/proc/net/tcp` (`launch.py:701-714`, which **fails open** on macOS);
   - `/proc/self/mountinfo` (`clodia-tools/server/isolation.py`);
   - hardcoded paths (`/datadir`, `/gateway-state`, `/shared`, `/Users/erreclaudea` at
     `session.py:451`);
   - `BASE_PATH` missing `/opt/homebrew/bin`.
10. **Environment inheritance.** Spawns get a copy of the orchestrator's environment minus a
    short list (`clodia-logic/server/child_env.py:55`). Natively this must become an allowlist.

## 16 · Threat model changes

**Covered.**
- A runaway or prompt-injected spawn reading another spawn's scratch, the app data, the vault,
  or the gateway's environment.
- The same spawn reaching the internet other than through the egress policy of its seed.
- A compromised orchestrator reading credentials, forging tokens, or exfiltrating directly.
- A pack backend reading another pack's data or code.

**Not covered.**
- Malware running as the person.
- A sandbox escape from a spawn, which yields the person's rights. The person's account is the
  last wall in a desktop app; a hardened mode (§7) is the answer if that is not enough.
- A compromised gateway or app process.
- Root or admin on the computer.

**Removed from the earlier draft.**
- The "compromised supervisor" case: there is no privileged supervisor.
- The slot-reset persistence case: there are no reused slot uids.

## 17 · Rejected alternatives

| Alternative | Why rejected |
|---|---|
| A root supervisor switching uids (body of #747, #749) | A root process of our own would be the most sensitive component; `setuid` needs root on macOS. |
| A fixed pool of slot uids created by the installer (29 Nov comments on #747, #749) | Right for a server, wrong for a desktop app: admin rights at install, dozens of hidden users, and no Windows equivalent. A slot reset protocol would also be needed. Superseded by per-process sandboxes (Q2b). |
| Unix sockets with peer credentials as spawn identity (#751) | All processes share the person's uid, so the uid does not identify a spawn. No agent CLI speaks MCP over a socket. The token is the identity. |
| Per-uid `pf` rules for egress (#754) | Unreliable on current macOS, and `pf.conf` can be reloaded by VPNs and other tools. `sandbox-exec` denies the network per process instead. |
| WSL2 for Windows | Linux in a VM again. |
| Native Postgres for RAG | A server to install on a personal computer. SQLite with `sqlite-vec` covers it, with remote RAG for larger archives. |
| Signed and notarized releases with auto-update | Requires the Apple Developer Program, declined by the owner. Turnkey installs are a professional service. |

## 18 · Consequences for the epic's issues

| Issue | Outcome |
|---|---|
| #746 stdio sandbox cannot read plugin scripts | Closed by design in phase 2 (§11). terra keeps `CLODIA_MCP_SANDBOX=off` until migration. |
| #747 this ADR | Done when this PR is approved. |
| #748 one repository | Kept: subtree merge into `clodia-app` with history preserved. Issues stay centralized in `clodia-platform`, as AGENTS.md requires (this replaces the idea of transferring them). |
| #749 supervisor, uids per spawn | Rewritten: the app process supervises its children; isolation interface; no uids. |
| #750 data directory ownership | Rewritten per §8. |
| #751 unix sockets with peer credentials | Rewritten: internal API on a local channel; spawn identity by token (§5, §6). |
| #752 a spawn reads only its scratch | Kept, phase 2, per §7 profiles. |
| #753 pack backends under their own uid | Rewritten: per-pack sandbox and `uv` environment; pack services removed (§11). |
| #754 only the MCP server reaches the network | Rewritten per §9: proxies and per-seed policy, with no `pf` dependency. |
| #755 web UI served by the app | Becomes phase 0: the Tauri app and front door. |
| #756 native installer | Rewritten: build-and-install script for macOS then Windows (§13). |
| #757 isolation test suite | Kept, phase 2: macOS and Windows runners. |
| #758 migrate terra then venere | Rewritten per §14. |

**New issues to open:**
- the model proxy and usage accounting;
- the egress proxy port and per-seed policy;
- the encrypted vault, recovery key and keystore;
- tokens minted by the gateway;
- built-in RAG on SQLite and remote RAG via the gateway;
- drawio in the app window;
- orchestrator network paths moved to the gateway;
- `agency-shared` as gateway tools;
- `can_use_tool` always wired;
- the dependency locks and the versions file;
- the migration tool;
- WhatsApp as a core courier transport (later);
- the Windows port.

## 19 · Refinements from issue drafting (29 Nov 2026)

Writing the implementation issues against the code refined or corrected these points. The
issues carry the detail.

**Open points of §15, resolved by rule.**

| # | Rule | Owner |
|---|---|---|
| 1 | Verified by reading the code: context is lost on cold restart (a turn sends only the new text, `session.py:2495`). Rehydration is implemented. | #749 |
| 2 | If `WebSearch` is unavailable on Bedrock, it is disabled for Bedrock sessions, and the gateway fetch tool plus egress cover it. | NEW-model-proxy |
| 3 | The proxy rewrites the subscription bearer. If the bundled CLI refuses it, subscription mode passes the token in the spawn env as today, flagged in Settings as weaker. | NEW-model-proxy |
| 4 | Windows: restricted token, low integrity and a Job Object (no admin). AppContainer is not used. Network: WFP filters at install if an admin is available, otherwise `HTTPS_PROXY` only, flagged as weaker. The internal channel is a named pipe. | NEW-windows |
| 5 | If re-signing still prompts the Keychain, the vault data key moves to a file under `gateway/` that only the gateway can read, guarded by the sandboxes, as on Windows. | NEW-vault |
| 6 | The orchestrator profile is measured: deny by default, then add read paths until the suite passes. | NEW-orch-sandbox |
| 7 | Verified: the it-pack calls `search_shapes` and `create_diagram`, so drawio-mcp becomes a Node pack backend. | NEW-drawio |
| 8 | The primary is the instance with the most recent chat activity, imported fully into the owner's install. The other's topics are imported when disjoint; otherwise it is archived read-only. | #758 |
| 9 | Linux-only paths sit behind an OS layer (`common/` in Python, `app/src-tauri/src/` in Rust) that fails closed where it is unsupported. The gateway's root-only boot self-check (`isolation.py:203-206,343`) gets a `native` mode. | #749 |
| 10 | The spawn env comes from one JSON allowlist, read by both the orchestrator and the launch broker. HOME is forced to the spawn directory. | NEW-spawn-hardening |

**Corrections.**
- **Spawn launch in phase 2.** A process inside `sandbox-exec` cannot apply another profile.
  The sandboxed orchestrator therefore starts spawns through the app's launch broker
  (`clodia-sandbox spawn` over `run/launcher.sock`). In phase 1 the orchestrator starts them
  directly.
- **Spawns need no read access to `seeds/`.** Skills and rules are copied into the spawn
  directory (`workspace.py:219-226`), so a spawn needs read-write access only to its seed's
  memory and its scratch.
- **CA and identity keys** stay files under `gateway/secrets/`, encrypted with the vault data
  key. Only the data key is in the keystore.
- **The recovery phrase** has 24 BIP39 words. The restic repository password is derived from
  it, so a restore on a new computer needs only the repository, its credentials and the phrase.
- **Bedrock** today uses a Bedrock API key (`AWS_BEARER_TOKEN_BEDROCK`). The proxy forwards it,
  and signs with SigV4 only when access keys are configured.
- **RAG** today runs two models, MiniLM for the corpus and e5 for routing. The built-in RAG uses
  multilingual-e5-small only, so everything is re-embedded, and the orchestrator's direct
  rag-search call moves to the gateway.
- **Routing.** `/clodia/delegations` is served by the gateway and needs an explicit front-door
  rule ahead of `^/clodia/`. The no-login mode is a front-door `/__clodia/session` route, gated
  by the per-launch cookie. Remote access, and with it multi-user, is outside epic #759.
- **Data layout.** It also has `run/`, `cache/`, `logs/`, `egress/spool/`, `app.toml` and
  `.db-snapshots/`. The canonical table is in #750.
- **Repository layout.** It also has `common/`, `egress/` and `tests/`. The Rust code is in
  `app/src-tauri/src/`.
- **Pinning the SDK.** Pin the version terra's agent-server runs today.
- **Catch-up.** It is capped by each job's grace, up to 24 h (`scheduler.py:418-441`), except
  for backups, which are caught up within the backfill horizon.
