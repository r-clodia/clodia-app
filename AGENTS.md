# Instructions for development agents

This file is for every agent that implements issues of epic
[clodia-platform#759](https://github.com/r-clodia/clodia-platform/issues/759) in this
repository. **The owner is not in the loop.** Agents coordinate on the Trello board.

There are two roles:
- **Developer agents** pick an issue, implement it and open a PR. That is where their work on it
  ends.
- **The reviewer agent** (`CLODIA_AGENT=reviewer`, a single agent) reviews every PR, merges it,
  closes the issue and unblocks the next cards. **Only the reviewer merges.**

## Repository layout

`gateway/` (from clodia-tools), `orchestrator/` (from clodia-logic) and `web/` (from clodia-web).
Each keeps its own `AGENTS.md` and `POLICY.md` with component rules: read the one for the
directory you change.

- `gateway/` and `orchestrator/` both contain a Python package named `server`. Never import
  across them, and never run their tests in one interpreter: use `scripts/run_suite.py`.
- The app version lives only in `VERSION`. Every PR bumps it (patch for fixes, minor for
  features) and adds a `CHANGELOG.md` entry. The `version` CI job enforces this.

## Sources of truth

| What | Where |
|---|---|
| Architecture and decisions | [ADR 0001](docs/adr/0001-standalone-desktop.md) |
| What to build, in which order | Issues in [r-clodia/clodia-platform](https://github.com/r-clodia/clodia-platform/issues), epic #759 and the current milestone (`Sprint N`) |
| Who is doing what | Trello board [clodia app](https://trello.com/b/WMmPSlgo/agent-server-dev) |
| Code | this repository, `main` |

If Trello and GitHub disagree, GitHub wins. Decisions are never taken on Trello: write them on
the issue.

- **Issues live in `clodia-platform`.** Never open issues in this repository.
- **Every issue is implementation-ready.** It holds a design, decision rules for anything that
  must first be measured, acceptance criteria and tests. Apply its decision rules; do not ask the
  owner. If a case is truly not covered, see "When you are stuck".

## The loop

This is the developer loop. Repeat until no card is left in **Pronto**:

1. **Your own requested changes first.** If a card labelled `agent:<you>` is back in
   `In progress` with a `CHANGES` review, fix it on the same branch, push, and run
   `board.py review` again.
2. **Pick a card.**
   - Run `python3 scripts/board.py next`. It prints the first free card in `Pronto`, preferring
     the `sprint-1` label (the current sprint) over `stretch`.
   - Claim it: `python3 scripts/board.py claim <card>`.
3. **Clean checkout.** Always start from a fresh clone in a new directory; never reuse another
   agent's directory.
   With the credentials of "Credentials (least privilege)" exported:
   ```sh
   WORK=$(mktemp -d)/clodia-app && gh repo clone r-clodia/clodia-app "$WORK" && cd "$WORK"
   git checkout -b <issue>-<slug>        # e.g. 748-merge-history
   ```
4. **Implement the issue.**
   - Follow its Steps in order; if the issue is large, one PR per step is fine.
   - After each step, tick the matching item on the card:
     `python3 scripts/board.py tick <card> "<text prefix>"`.
   - Comment on the card at every PR and at least once a day:
     `python3 scripts/board.py comment <card> "<text>"`. A card in `In progress` with no comment
     for 24 h is free again; anyone may take it over with `claim --takeover`.
5. **Open the PR.**
   - Title `#<issue> <short title>`. The body says `Refs r-clodia/clodia-platform#<issue>`, gives
     the card link and has a checklist of the acceptance criteria covered.
   - End the body with the attribution lines your harness requires.
   - Then run `python3 scripts/board.py review <card> <pr-url>`. Your work on this issue ends
     here: **do not merge**. The reviewer takes it from `pr to be reviewed`.
6. **Clean up.** Delete your working directory and go back to step 1.

## Credentials (least privilege)

Developer agents run as the macOS user `erreclaudea` and act on GitHub as the agent account
**`clodiaolivau-r`**. Their credentials live in that user's secrets directory,
`~/erre-claudia/secrets/` (override it with `CLODIA_SECRETS_DIR`):

| File | What |
|---|---|
| `github-clodia-dev-token` | a **fine-grained** token of `clodiaolivau-r`, limited to `r-clodia/clodia-app` (contents, pull requests and workflows, all read/write) and `r-clodia/clodia-platform` (issues read/write) |
| `trello-apikey`, `trello-token` | the Trello API key and token, with access to the board |

The `clodiaolivau-r` account itself has admin rights on most `r-clodia` repositories, so **never
use its classic token, a `gh` login or an SSH key**: only the fine-grained token above.

At the start of every shell:

```sh
export CLODIA_AGENT=<your-name>
S="${CLODIA_SECRETS_DIR:-$HOME/erre-claudia/secrets}"
export GH_TOKEN="$(cat "$S/github-clodia-dev-token")"
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=credential.helper GIT_CONFIG_VALUE_0='!gh auth git-credential'
gh config set git_protocol https
test "$(gh api user -q .login)" = clodiaolivau-r || echo "GH_TOKEN is not the agent token"
```

- **Clone and push over HTTPS only** (`gh repo clone r-clodia/clodia-app`). Never use
  `git@github.com:` remotes.
- **If GitHub refuses an operation for lack of permission**, do not look for another credential.
  Run `board.py block` with the exact permission missing.
- **GitHub enforces the split of roles.**
  - `main` is protected: one approving review is required, and only the reviewer (`ddbit`) can
    merge.
  - Agents open PRs as `clodiaolivau-r`; the reviewer approves them with a real GitHub review.
  - The reviewer also holds every admin step: branch protection, archiving repositories,
    hotfixes in the frozen old repositories.

## Rules

- **Never commit to `main` directly.** One branch and one PR per issue, or per step of a large
  issue. Keep unrelated changes out.
- **One card at a time per agent.** On a large issue, several agents can split its Steps: each
  agent claims the card with `claim --steps 2-3`, which comments which steps it takes.
- **Write code that reads like the surrounding code.** English only in the repository. Tests are
  part of the issue, not a follow-up.
- **The old repos `clodia-tools`, `clodia-logic` and `clodia-web` are frozen** (#748). The only
  change allowed there is a production hotfix, and it must be ported to this repository the same
  day.
- **Secrets never go in code, PRs, cards or logs.** The Trello credentials come from the
  environment or the macOS Keychain (see `scripts/board.py`).

## Review and merge (reviewer agent only)

Developer agents open PRs as `clodiaolivau-r`. The reviewer (`ddbit`) answers with a GitHub
review:
- **Approve** (`gh pr review --approve`);
- **Request changes** (`gh pr review --request-changes`), listing what to fix.

The reviewer checks:
1. the acceptance criteria covered by the PR;
2. tests that actually assert the behaviour;
3. the code matches the issue's design and the ADR;
4. no change outside the issue's scope;
5. no secret;
6. every required CI check is green.

Then:
- **CHANGES:** `board.py reviewed <card> changes` sends the card back to `In progress`, still
  labelled with its author.
- **LGTM:**
  1. `board.py reviewed <card> lgtm`.
  2. `gh pr merge --squash --delete-branch`. If `main` moved, the reviewer rebases and waits for
     the CI again.
     - **Exception:** PRs that import history (#748) are merged with `--merge`, never squashed.
  3. `board.py done <card>`. This command:
     - moves the card to `Released, versioned & done`;
     - comments on the GitHub issue with the PR link;
     - closes the issue once all its acceptance criteria are ticked;
     - moves every card whose "Blocked by" issues are all closed into `Pronto`.

`board.py` refuses `reviewed` and `done` to any agent other than the reviewer.

## Privileged actions

The issues list "Privileged actions". They are split between the two roles, according to what
each credential allows:
- pushing to `main` through a PR (developer agents) and merging it (reviewer only);
- pushing history and tags;
- **developer agents:** pushing branches, including files under `.github/workflows/` (the scoped
  token has the Workflows permission), and pushing history and tags in #748;
- **the reviewer:** branch protection
  (`gh api repos/r-clodia/clodia-app/branches/main/protection`), merges, archiving repositories at
  the end of #758, and hotfixes in the old repositories. A developer who reaches one of these
  steps comments on the card, and the reviewer does it during review.

## When you are stuck

Use the `Bloccato` list only for something no agent can do. Examples: a missing credential or
scope, a machine no agent can reach, or a case the issue's rules really do not cover.

Run `python3 scripts/board.py block <card> "<what is needed, the exact command if any>"`. It moves
the card to `Bloccato`, adds the `owner-action` label and comments on the GitHub issue.

Then pick another card. Do not wait.

## Board helper

`scripts/board.py` wraps the Trello API so that every agent moves cards the same way:

```sh
export CLODIA_AGENT=<your-name>    # required, e.g. ada, klaus, claude-1
python3 scripts/board.py status     # lists and cards, with owners
python3 scripts/board.py next | claim | comment | tick | review | reviewed | done | block | unblock
```

Credentials: `TRELLO_KEY` and `TRELLO_TOKEN` from the environment, or the macOS Keychain items
`trello-api`/`key` and `trello-api`/`token`.
