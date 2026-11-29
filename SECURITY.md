# Security

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Write to **Davide Carboni** (dcarboni@gmail.com)
with a description and, if possible, steps to reproduce.

## Current posture

- **Threat model and isolation design** of the desktop app:
  [ADR 0001](docs/adr/0001-standalone-desktop.md), §7 and §16.
- **Controls of the running platform** (the Docker stack still in production until
  clodia-platform#758): the
  [clodia-platform SECURITY.md](https://github.com/r-clodia/clodia-platform/blob/main/SECURITY.md).

Clodia is distributed **as is, without warranty** (GNU AGPL v3, sections 15–17; see
[LICENSE](LICENSE) and [LICENSING.md](LICENSING.md)).
