#!/usr/bin/env python3
"""Refresh the local read-only copy of the epic's issues (reviewer only).

Local agents read issues from /Users/Shared/clodia-dev/issues instead of GitHub
(see AGENTS.md). The reviewer runs this after editing issues or publishing.
Needs `gh` with read access to r-clodia/clodia-platform.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

REPO = "r-clodia/clodia-platform"
EPIC = 759
OUT = os.environ.get("CLODIA_ISSUES_DIR", "/Users/Shared/clodia-dev/issues")


def gh_json(path: str):
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout)


def main() -> int:
    epic = gh_json(f"repos/{REPO}/issues/{EPIC}")
    numbers = sorted({EPIC, *(int(n) for n in __import__("re").findall(r"#(\d+)", epic["body"]))})
    os.makedirs(OUT, exist_ok=True)
    index = [f"# Issues of epic #{EPIC} (exported from {REPO})", "",
             "Source of truth: GitHub. Read-only copy for local agents, refreshed by the reviewer "
             "(`scripts/export_issues.py`).", "", "| # | State | Title |", "|---|---|---|"]
    for n in numbers:
        i = gh_json(f"repos/{REPO}/issues/{n}")
        if "pull_request" in i:
            continue
        path = os.path.join(OUT, f"{n}.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# #{n} · {i['title']}\n\nState: {i['state']} · {i['html_url']}\n\n{i['body'] or ''}\n")
        os.chmod(path, 0o664)
        index.append(f"| [#{n}]({n}.md) | {i['state']} | {i['title']} |")
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(index) + "\n")
    print(f"{len(index) - 6} issues exported to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
