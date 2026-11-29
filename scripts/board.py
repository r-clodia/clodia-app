#!/usr/bin/env python3
"""Trello board helper for the development agents (see AGENTS.md).

Every agent moves cards through this script, so the board stays consistent:
claims are labels ``agent:<name>`` plus a comment; unblocking reads the
"Blocked by" line of the card and treats a blocker as done when its card is in
the done list, or when the local issue copy says it is closed. Agents work
locally (see AGENTS.md), so this script never talks to GitHub.

Credentials: TRELLO_KEY / TRELLO_TOKEN, else the files trello-apikey (or trello-key) / trello-token in
CLODIA_SECRETS_DIR (default ~/erre-claudia/secrets), else the macOS Keychain items
``trello-api``/``key`` and ``trello-api``/``token``. Agent name: CLODIA_AGENT.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

BOARD = "6a08ea0b2e18eab54cd8c8ec"
ISSUES_DIR = os.environ.get("CLODIA_ISSUES_DIR", "/Users/Shared/clodia-dev/issues")
STALE_HOURS = 24
REVIEWER = os.environ.get("CLODIA_REVIEWER", "reviewer")

BACKLOG = "Sprint backlog"
READY = "Pronto"
DOING = "In progress"
BLOCKED = "Bloccato"
TO_REVIEW = "pr to be reviewed"
TO_MERGE = "pr ready to merge"
DONE = "Released, versioned & done"


SECRETS_DIR = os.environ.get("CLODIA_SECRETS_DIR", os.path.expanduser("~/erre-claudia/secrets"))


def _secret(env: str, account: str) -> str:
    value = os.environ.get(env)
    if value:
        return value
    names = {"key": ("trello-apikey", "trello-key"), "token": ("trello-token",)}[account]
    for name in names:
        path = os.path.join(SECRETS_DIR, name)
        if os.path.isfile(path):
            with open(path) as f:
                return f.read().strip()
    try:
        return subprocess.run(
            ["security", "find-generic-password", "-s", "trello-api", "-a", account, "-w"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sys.exit(f"missing Trello credential: set {env}, or create {path}, or the Keychain item trello-api/{account}")


KEY = _secret("TRELLO_KEY", "key")
TOKEN = _secret("TRELLO_TOKEN", "token")


def api(method: str, path: str, **params):
    params.update(key=KEY, token=TOKEN)
    url = "https://api.trello.com/1" + path
    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method)) as r:
        body = r.read()
    return json.loads(body) if body else None


def agent() -> str:
    name = os.environ.get("CLODIA_AGENT", "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name):
        sys.exit("set CLODIA_AGENT to your agent name (lowercase, e.g. ada, claude-1)")
    return name


class Board:
    def __init__(self) -> None:
        self.lists = {l["name"]: l["id"] for l in api("GET", f"/boards/{BOARD}/lists", filter="open", fields="name")}
        self.list_names = {v: k for k, v in self.lists.items()}
        self.labels = {l["name"]: l["id"] for l in api("GET", f"/boards/{BOARD}/labels", fields="name", limit=1000)}
        self.cards = api("GET", f"/boards/{BOARD}/cards/open",
                         fields="name,idList,idLabels,desc,shortUrl,dateLastActivity,pos")

    def list_of(self, card) -> str:
        return self.list_names.get(card["idList"], "?")

    def label_names(self, card) -> list[str]:
        ids = {v: k for k, v in self.labels.items()}
        return [ids.get(i, "") for i in card["idLabels"]]

    def owner(self, card) -> str | None:
        for n in self.label_names(card):
            if n.startswith("agent:"):
                return n[len("agent:"):]
        return None

    def find(self, ref: str):
        ref = ref.strip()
        for c in self.cards:
            if ref.startswith("#") and c["name"].startswith(ref + " "):
                return c
            if ref in (c["id"], c["shortUrl"]) or c["shortUrl"].endswith("/" + ref):
                return c
        sys.exit(f"card not found: {ref}")

    def label_id(self, name: str, color: str = "purple") -> str:
        if name not in self.labels:
            self.labels[name] = api("POST", "/labels", name=name, color=color, idBoard=BOARD)["id"]
        return self.labels[name]

    def move(self, card, list_name: str, pos: str = "bottom") -> None:
        api("PUT", f"/cards/{card['id']}", idList=self.lists[list_name], pos=pos)
        card["idList"] = self.lists[list_name]

    def set_labels(self, card, add=(), remove=()) -> None:
        ids = [i for i in card["idLabels"] if i not in {self.labels.get(r) for r in remove}]
        ids += [self.label_id(a) for a in add if self.label_id(a) not in ids]
        api("PUT", f"/cards/{card['id']}", idLabels=",".join(ids))
        card["idLabels"] = ids

    def comment(self, card, text: str) -> None:
        api("POST", f"/cards/{card['id']}/actions/comments", text=text)


def issue_of(card) -> int | None:
    m = re.match(r"#(\d+)\b", card["name"])
    return int(m.group(1)) if m else None


def blocked_by(card) -> list[int]:
    m = re.search(r"Blocked by:([^·\n]*)", card["desc"])
    return [int(n) for n in re.findall(r"#(\d+)", m.group(1))] if m else []


def issue_done(b: "Board", n: int) -> bool:
    """A blocker is done when its card is in the done list or, for issues with
    no card on the board, when the local issue copy says it is closed."""
    for c in b.cards:
        if issue_of(c) == n:
            return b.list_of(c) == DONE
    try:
        with open(os.path.join(ISSUES_DIR, f"{n}.md"), encoding="utf-8") as f:
            return any(line.startswith("State: closed") for line in f.read().splitlines()[:5])
    except OSError:
        return False


def stale(card) -> bool:
    last = dt.datetime.fromisoformat(card["dateLastActivity"].replace("Z", "+00:00"))
    return dt.datetime.now(dt.timezone.utc) - last > dt.timedelta(hours=STALE_HOURS)


def cmd_status(b: Board, a) -> None:
    order = [BACKLOG, READY, DOING, BLOCKED, TO_REVIEW, TO_MERGE, DONE]
    for name in order:
        cards = sorted((c for c in b.cards if b.list_of(c) == name), key=lambda c: c["pos"])
        print(f"== {name} ({len(cards)})")
        for c in cards:
            who = b.owner(c)
            print(f"   {c['name'][:80]}" + (f"  [{who}]" if who else "") + f"  {c['shortUrl']}")


def cmd_next(b: Board, a) -> None:
    free = [c for c in b.cards if b.list_of(c) == READY and not b.owner(c)]
    free.sort(key=lambda c: ("sprint-1" not in b.label_names(c), c["pos"]))
    if not free:
        print("no free card in Pronto")
        return
    print(f"{free[0]['name']}  {free[0]['shortUrl']}")


def cmd_claim(b: Board, a) -> None:
    me = agent()
    c = b.find(a.card)
    who = b.owner(c)
    if who and who != me:
        if not (a.takeover and stale(c)):
            sys.exit(f"card already claimed by {who}" + ("" if a.takeover else "; use --takeover only if stale for 24 h"))
        b.set_labels(c, remove=[f"agent:{who}"])
    if not a.steps and b.list_of(c) not in (READY, DOING):
        sys.exit(f"card is in '{b.list_of(c)}', claim only from {READY}")
    b.set_labels(c, add=[f"agent:{me}"])
    n = issue_of(c)
    branch = a.branch or (f"{n}-<slug>" if n else "<slug>")
    note = f"preso: {me} · branch {branch}" + (f" · step {a.steps}" if a.steps else "")
    if who and who != me:
        note = f"ripreso da {me} (inattiva da oltre {STALE_HOURS} h, era di {who}) · branch {branch}"
    b.comment(c, note)
    b.move(c, DOING)
    print(f"claimed {c['name']}")


def cmd_comment(b: Board, a) -> None:
    c = b.find(a.card)
    b.comment(c, f"{agent()}: {a.text}")


def cmd_tick(b: Board, a) -> None:
    c = b.find(a.card)
    for cl in api("GET", f"/cards/{c['id']}/checklists"):
        for it in cl["checkItems"]:
            if it["name"].startswith(a.prefix):
                api("PUT", f"/cards/{c['id']}/checkItem/{it['id']}", state="complete")
                print(f"ticked [{cl['name']}] {it['name'][:70]}")
                return
    sys.exit("no checklist item starts with that text")


def cmd_review(b: Board, a) -> None:
    c = b.find(a.card)
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", a.branch) or a.branch in ("main", "master"):
        sys.exit("give the name of your branch in the shared repository")
    text = f"{agent()}: branch `{a.branch}` pronto nel repo condiviso, in attesa di review"
    if a.summary:
        text += f"\n\n{a.summary}"
    b.comment(c, text)
    b.move(c, TO_REVIEW)


def reviewer_only() -> str:
    me = agent()
    if me != REVIEWER:
        sys.exit(f"only the reviewer agent ({REVIEWER}) reviews and merges; developers stop at `review`")
    return me


def cmd_reviewed(b: Board, a) -> None:
    c = b.find(a.card)
    me = reviewer_only()
    if a.verdict == "lgtm":
        b.comment(c, f"review {me}: LGTM" + (f"\n\n{a.note}" if a.note else ""))
        b.move(c, TO_MERGE)
    else:
        b.comment(c, f"review {me}: CHANGES richieste\n\n{a.note or '(vedi sopra)'}")
        b.move(c, DOING)


def cmd_done(b: Board, a) -> None:
    reviewer_only()
    c = b.find(a.card)
    b.move(c, DONE)
    b.set_labels(c, remove=["owner-action"])
    open_items = [it["name"] for cl in api("GET", f"/cards/{c['id']}/checklists")
                  if cl["name"].startswith("Acceptance") for it in cl["checkItems"] if it["state"] != "complete"]
    text = f"{agent()}: unita in main del repo condiviso" + (f" ({a.commit})" if a.commit else "")
    text += ". La issue GitHub si chiude alla prossima pubblicazione."
    if open_items:
        text += "\n\nCriteri di accettazione non ancora spuntati:\n" + "\n".join(f"- {i}" for i in open_items)
    b.comment(c, text)
    unblock(b)


def unblock(b: Board) -> None:
    for c in b.cards:
        if b.list_of(c) != BACKLOG or not issue_of(c):
            continue
        deps = blocked_by(c)
        if deps and all(issue_done(b, d) for d in deps):
            b.move(c, READY, pos="top" if "sprint-1" in b.label_names(c) else "bottom")
            b.comment(c, "sbloccata: tutte le dipendenze sono fatte (" + ", ".join(f"#{d}" for d in deps) + ")")
            print(f"unblocked {c['name']}")


def cmd_unblock_scan(b: Board, a) -> None:
    unblock(b)


def cmd_block(b: Board, a) -> None:
    c = b.find(a.card)
    b.move(c, BLOCKED)
    b.set_labels(c, add=["owner-action"])
    b.comment(c, f"{agent()}: serve: {a.text}")


def cmd_unblock(b: Board, a) -> None:
    c = b.find(a.card)
    b.set_labels(c, remove=["owner-action"])
    b.move(c, DOING)
    b.comment(c, f"{agent()}: sbloccata, si riprende")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("status")
    s.add_parser("next")
    s.add_parser("scan", help="move every card whose blockers are closed into Pronto")
    x = s.add_parser("claim"); x.add_argument("card"); x.add_argument("--branch"); x.add_argument("--steps"); x.add_argument("--takeover", action="store_true")
    x = s.add_parser("comment"); x.add_argument("card"); x.add_argument("text")
    x = s.add_parser("tick"); x.add_argument("card"); x.add_argument("prefix")
    x = s.add_parser("review"); x.add_argument("card"); x.add_argument("branch"); x.add_argument("--summary")
    x = s.add_parser("reviewed"); x.add_argument("card"); x.add_argument("verdict", choices=["lgtm", "changes"]); x.add_argument("note", nargs="?")
    x = s.add_parser("done"); x.add_argument("card"); x.add_argument("--commit")
    x = s.add_parser("block"); x.add_argument("card"); x.add_argument("text")
    x = s.add_parser("unblock"); x.add_argument("card")
    a = p.parse_args()
    handlers = {"status": cmd_status, "next": cmd_next, "scan": cmd_unblock_scan, "claim": cmd_claim,
                "comment": cmd_comment, "tick": cmd_tick, "review": cmd_review, "reviewed": cmd_reviewed,
                "done": cmd_done, "block": cmd_block, "unblock": cmd_unblock}
    handlers[a.cmd](Board(), a)


if __name__ == "__main__":
    main()
