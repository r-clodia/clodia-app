#!/usr/bin/env python3
"""Run the unittest suite of one Python component and judge the result.

`make test` in `gateway/` and `orchestrator/`, and every CI job, call this
script, so the way a suite runs lives in one place (decision record 34). The
two components both have a package named `server`, so each suite runs in its
own interpreter with its own directory as cwd (clodia-platform#748).

Two ways to judge a run:

- `--min N` (Linux, macOS): green only if unittest exits 0 AND at least N tests
  were executed. Exit code and count are two different failures: a suite that
  does not load exits 0 with zero tests collected (clodia-platform#263).
- `--baseline FILE` (Windows, until clodia-platform#774): green when the number
  of passed tests is at least `FILE[component]`. Failing tests are tolerated
  there; a drop below the measured baseline is not. A missing entry means
  "measuring": the run is green and prints the number to record.

The counts go to stdout (`Ran N`, `passed=K`) and, as JSON, to
`$RUNNER_TEMP/suite-<component>.json` when RUNNER_TEMP is set.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENTS = ("gateway", "orchestrator")

_RAN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
_SUMMARY = re.compile(r"^(OK|FAILED)(?: \(([^)]*)\))?\s*$", re.MULTILINE)


def parse_counts(output: str) -> dict:
    """`ran`, `failures`, `errors`, `skipped`, `executed` and `passed` from the
    tail of a unittest run. Missing summary → zero tests, never a guess."""
    ran = [int(n) for n in _RAN.findall(output)]
    counts = {"ran": ran[-1] if ran else 0, "failures": 0, "errors": 0, "skipped": 0,
              "expected_failures": 0, "unexpected_successes": 0}
    summaries = _SUMMARY.findall(output)
    if summaries:
        _, detail = summaries[-1]
        for part in filter(None, (p.strip() for p in detail.split(","))):
            key, _, value = part.partition("=")
            key = key.strip().replace(" ", "_")
            if key in counts and value.strip().isdigit():
                counts[key] = int(value)
    counts["executed"] = counts["ran"] - counts["skipped"]
    counts["passed"] = max(0, counts["executed"] - counts["failures"] - counts["errors"]
                           - counts["unexpected_successes"])
    return counts


def judge_min(returncode: int, counts: dict, minimum: int) -> tuple[bool, str]:
    if returncode != 0:
        return False, f"unittest exited {returncode}"
    if counts["executed"] < minimum:
        return False, (f"only {counts['executed']} tests executed, minimum {minimum}: the suite "
                       f"did not run in full, so green here would mean nothing")
    return True, f"{counts['executed']} tests executed (minimum {minimum})"


def judge_baseline(counts: dict, baseline: dict, component: str) -> tuple[bool, str]:
    if component not in baseline:
        return True, (f"measuring: passed={counts['passed']}; record it as "
                      f"\"{component}\": {counts['passed']} in the baseline file")
    floor = int(baseline[component])
    if counts["passed"] < floor:
        return False, f"passed={counts['passed']} is below the baseline {floor}"
    return True, f"passed={counts['passed']} meets the baseline {floor}"


def test_env(base: dict) -> dict:
    """The sandbox the gateway Makefile always exported: nothing the suite
    touches lives in a real data directory (clodia-platform#541, #545 §6), and
    no test can reach a real gateway or agent-server (port 9, discard)."""
    env = dict(base)
    sandbox = tempfile.mkdtemp(prefix="clodia-suite-")
    env.update({
        "CLODIA_TOOLS_MCP_URL": "http://127.0.0.1:9/mcp/",
        "AGENT_SERVER_URL": "http://127.0.0.1:9",
        "CLODIA_AUDIT_DIR": os.path.join(sandbox, "audit", "store"),
        "CLODIA_AUDIT_KEY_DIR": os.path.join(sandbox, "audit", "key"),
        "CLODIA_DATA": os.path.join(sandbox, "data"),
        "CLODIA_TOOLS_STATE_DIR": os.path.join(sandbox, "state"),
        "CLODIA_TOPICS_ROOT": os.path.join(sandbox, "topics"),
        "CLODIA_SPAWNS_ROOT": os.path.join(sandbox, "spawns"),
        "CLODIA_SECRETS_DIR": os.path.join(sandbox, "secrets"),
        "CLODIA_PKI_CERTS": os.path.join(sandbox, "pki", "certs"),
        "CLODIA_PKI_REVOKED": os.path.join(sandbox, "pki", "revoked.json"),
        "CLODIA_VAULT_DIR": os.path.join(sandbox, "vault"),
        # The app's layout (#750): one root, and the code next to it.
        "CLODIA_HOME": os.path.join(sandbox, "home"),
        "CLODIA_BUNDLE_ROOT": os.path.join(ROOT, "orchestrator"),
        "PYTHONIOENCODING": "utf-8",
    })
    return env


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("component", choices=COMPONENTS)
    judge = p.add_mutually_exclusive_group()
    judge.add_argument("--min", type=int, default=0, help="minimum number of executed tests")
    judge.add_argument("--baseline", help="JSON file {component: minimum passed} (ratchet mode)")
    p.add_argument("--python", default=sys.executable, help="interpreter that runs the suite")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--one", metavar="T", help="run only this module, class or method, in the same sandbox")
    a = p.parse_args(argv)
    # The suites print non-ASCII text (arrows, accents); a Windows console
    # defaults to cp1252 and would make the runner crash, not the tests.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    cmd = [a.python, "-m", "unittest", "discover", "-s", "server", "-t", ".", "-p", "test_*.py"]
    if a.one:
        cmd = [a.python, "-m", "unittest", a.one]
    if a.verbose or a.one:
        cmd.append("-v")
    proc = subprocess.run(cmd, cwd=os.path.join(ROOT, a.component), env=test_env(os.environ),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace")
    sys.stdout.write(proc.stdout)
    counts = parse_counts(proc.stdout)
    counts["returncode"] = proc.returncode

    if a.baseline:
        try:
            with open(a.baseline, encoding="utf-8") as f:
                baseline = json.load(f)
        except FileNotFoundError:
            baseline = {}
        ok, why = judge_baseline(counts, baseline, a.component)
    else:
        ok, why = judge_min(proc.returncode, counts, a.min)

    print(f"Ran {counts['ran']} · executed={counts['executed']} · passed={counts['passed']} "
          f"· failures={counts['failures']} · errors={counts['errors']} · skipped={counts['skipped']}")
    print(("ok: " if ok else "::error::") + why)
    if os.environ.get("RUNNER_TEMP"):
        with open(os.path.join(os.environ["RUNNER_TEMP"], f"suite-{a.component}.json"), "w") as f:
            json.dump({"component": a.component, "ok": ok, **counts}, f)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
