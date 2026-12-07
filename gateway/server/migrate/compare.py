"""`migrate compare`: decision rule 8 of #758 on two bundles.

The primary is the one with the more recent chat activity: it is imported
whole. The other's topics are imported (`--topics-only`) when no `tier/name`
is in both; otherwise it is archived read-only. Its seeds, jobs and
credentials are never imported."""
from __future__ import annotations

from .bundle import open_bundle


def run(a: str, b: str) -> dict:
    with open_bundle(a) as x, open_bundle(b) as y:
        sa, sb = x.survey(), y.survey()
        ha, hb = x.manifest.get("host"), y.manifest.get("host")
    first = (sa.get("last_chat_activity") or 0) >= (sb.get("last_chat_activity") or 0)
    (p, ps, ph), (s, ss, sh) = ((a, sa, ha), (b, sb, hb)) if first else ((b, sb, hb), (a, sa, ha))
    common = sorted(set(ps.get("topics") or []) & set(ss.get("topics") or []))
    return {"primary": {"bundle": p, "host": ph, "last_chat_activity": ps.get("last_chat_activity")},
            "secondary": {"bundle": s, "host": sh, "last_chat_activity": ss.get("last_chat_activity")},
            "common_topics": common,
            "secondary_action": "archive" if common else "import-topics-only",
            "commands": ([f"clodia-app migrate import {p}"]
                         + ([f"clodia-app migrate import {s} --topics-only"] if not common else []))}
