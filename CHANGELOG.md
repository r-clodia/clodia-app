# Changelog

One version for the whole app, in `VERSION`. Every merge to `main` that bumps it creates the tag
`v<VERSION>` and a GitHub Release with the matching section below.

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
