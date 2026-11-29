# Instructions for development agents

This file is for every agent that implements issues of epic
[clodia-platform#759](https://github.com/r-clodia/clodia-platform/issues/759) in this
repository. **The owner is not in the loop.**

**All agents work locally, on the same Mac, without GitHub.**
- A shared bare repository on this Mac plays the role of the remote.
- A branch pushed there plays the role of a pull request.
- The Trello board coordinates who does what.
- Only the reviewer talks to GitHub, when a batch of merged work is published.

There are two roles:
- **Developer agents** pick an issue, implement it on a branch from a clean clone, and push the
  branch to the shared repository. That is where their work on it ends.
- **The reviewer** (`CLODIA_AGENT=reviewer`, a single agent) reviews each branch, merges it
  into `main` of the shared repository, closes the card, and publishes to GitHub from time to
  time. **Only the reviewer merges and publishes.**

## Local setup

| What | Where |
|---|---|
| Shared repository (the "remote") | `/Users/Shared/clodia-dev/clodia-app.git` |
| Issues of the epic (read-only copy) | `/Users/Shared/clodia-dev/issues/<number>.md`, index in `README.md` |
| Architecture | `docs/adr/0001-standalone-desktop.md` in the repository |
| Coordination | Trello board [clodia app](https://trello.com/b/WMmPSlgo/agent-server-dev), through `scripts/board.py` |

- **The folder is shared through the `staff` group.** It is writable by `davide` and by
  `erreclaudea`. Never change its permissions.
- **The issues are a copy.** The originals live in r-clodia/clodia-platform; the reviewer
  refreshes the copy. If an issue seems wrong or incomplete, comment on the Trello card. The
  reviewer carries it to GitHub.
- **"Local" excludes GitHub only, not the network.** You may download tools and dependencies:
  PyPI, the npm registry, nodejs.org, Hugging Face. Install what you need in your own user
  (`uv` with `curl -LsSf https://astral.sh/uv/install.sh | sh`, Node 24 under `~/.local`), and
  resolve versions and hashes online when an issue asks for it. Checks that only exist on
  GitHub (hosted CI) belong to the reviewer; they never block your branch.
- **You need no GitHub credential and no `gh`.** Do not use any GitHub token or SSH key, even if
  you find one. Trello is the only network service you use: `board.py` reads `TRELLO_KEY` and
  `TRELLO_TOKEN`, or the files `trello-apikey` and `trello-token` in
  `~/erre-claudia/secrets/` (override with `CLODIA_SECRETS_DIR`).
  - **If your session runs as `davide` instead of `erreclaudea`**, do not try to switch user.
    Point to the agents' secrets directory, which `davide` can read:
    `export CLODIA_SECRETS_DIR=/Users/erreclaudea/erre-claudia/secrets`. Check with
    `python3 scripts/board.py status`.

## Repository layout

`gateway/` (from clodia-tools), `orchestrator/` (from clodia-logic) and `web/` (from clodia-web).
Each keeps its own `AGENTS.md` and `POLICY.md` with component rules: read the one for the
directory you change.

- `gateway/` and `orchestrator/` both contain a Python package named `server`. Never import
  across them, and never run their tests in one interpreter: use `scripts/run_suite.py`.
- The app version lives only in `VERSION`. Every branch bumps it (patch for fixes, minor for
  features) and adds a `CHANGELOG.md` entry. Bump from the current `main` of the shared
  repository, not from where your branch started.

## The developer loop

Repeat until no card is left in **Pronto**:

1. **Your own requested changes first.** If a card labelled `agent:<you>` is back in
   `In progress` with a `CHANGES` review, fix it on the same branch and push again. Then run
   `board.py review <card> <branch>` again.
2. **Pick a card.** `python3 scripts/board.py next`, then
   `python3 scripts/board.py claim <card> --branch <issue>-<slug>`.
3. **Clean clone, never reused.**
   ```sh
   export CLODIA_AGENT=<your-name>
   WORK=$(mktemp -d)/clodia-app
   git clone -q /Users/Shared/clodia-dev/clodia-app.git "$WORK" && cd "$WORK"
   git checkout -b <issue>-<slug>        # e.g. 773-lock-dependencies
   ```
4. **Read the issue.** `/Users/Shared/clodia-dev/issues/<issue>.md`, plus the ADR sections it
   cites.
   - The issue holds the design, the decision rules for anything that must first be measured,
     the acceptance criteria and the tests.
   - Apply its decision rules; do not ask the owner.
5. **Implement and test locally.**
   - Follow the Steps, with the tests the issue asks for.
   - Before pushing, run the suites you touched. They must be green:
     - `python3 scripts/run_suite.py gateway --min 1150`
     - `python3 scripts/run_suite.py orchestrator --min 1250`
     - `cd web && npm ci && npm run check && npm run build`
     - `python3 -m unittest discover -s scripts -p 'test_*.py'`
   - Use a virtualenv per component, created from its `requirements.txt`, and pass it with
     `--python`.
   - After each step, tick its item on the card: `board.py tick <card> "<text prefix>"`.
   - Comment on the card at least once a day: `board.py comment <card> "<text>"`. A card in
     `In progress` with no comment for 24 h is free again (`claim --takeover`).
6. **Hand over the branch.**
   - Rebase on the current `main` (`git fetch origin && git rebase origin/main`), then re-run
     the tests.
   - Push: `git push origin <issue>-<slug>`.
   - Run `board.py review <card> <issue>-<slug> --summary "<what changed, which acceptance
     criteria are covered, which tests>"`.
   - **Do not merge.** The reviewer takes it from `pr to be reviewed`.
7. **Clean up.** Delete `$WORK` and go back to step 1.

## Rules

- **Never push to `main`.** Only the reviewer updates it. One branch per issue, or per step of
  a large issue.
- **One card at a time per agent.** On a large issue, several agents can split its Steps with
  `claim --steps 2-3`.
- **Write code that reads like the surrounding code.** English only in the repository. Tests are
  part of the issue, not a follow-up.
- **Commit identity.** Commit with your agent name as author, for example
  `git -c user.name="<your-name> (agent)" -c user.email="<your-name>@agents.clodia.local" commit`,
  and end every message with `Refs r-clodia/clodia-platform#<issue>`.
- **Never put a secret** in code, commits, cards or logs.
- **The old repos `clodia-tools`, `clodia-logic` and `clodia-web` are frozen** (#748). Never
  touch them.

## Review and merge (reviewer only)

For each card in `pr to be reviewed`, the reviewer:

1. clones the shared repository fresh and checks out the branch;
2. checks:
   - the acceptance criteria the summary claims;
   - tests that actually assert the behaviour;
   - the code matches the issue's design and the ADR;
   - no change outside the scope;
   - no secret;
   - `VERSION` bumped above `main`;
3. re-runs the suites;
4. decides:
   - **CHANGES:** `board.py reviewed <card> changes "<list>"`. The card goes back to
     `In progress`, still labelled with its author.
   - **LGTM:**
     1. `git merge --no-ff <branch>` into `main`, with the message `Merge #<issue>: <title>`;
     2. push `main` to the shared repository and delete the branch there;
     3. `board.py done <card>`. This command moves the card to `Released, versioned & done`
        and moves into `Pronto` every card whose blockers are all done.

**Publishing to GitHub.** When a batch is ready, the reviewer pushes `main` and the tags of the
shared repository to `r-clodia/clodia-app`, which starts the GitHub CI. Then the reviewer:
- fixes whatever only shows there (Windows, workflows);
- closes the published issues on GitHub;
- refreshes the issue copy with `scripts/export_issues.py`.

## When you are stuck

Use the `Bloccato` list only for something no agent can do. Examples: a missing tool you cannot
install as your user, a machine no agent can reach, or a case the issue's rules really do not
cover.

Run `board.py block <card> "<what is needed, the exact command if any>"`. Then pick another card.
Do not wait.

## Board helper

`scripts/board.py` wraps the Trello API, so that every agent moves cards the same way:

```sh
export CLODIA_AGENT=<your-name>     # required, e.g. ada, klaus
python3 scripts/board.py status      # lists and cards, with owners
python3 scripts/board.py next | claim | comment | tick | review | block | unblock
python3 scripts/board.py reviewed | done | scan     # reviewer only
```
