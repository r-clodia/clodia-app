"""`migrate verify`: the native data directory against the bundle it came from.

Every file the mapping copies must be at its destination with its size; the
topics (`tier/name`) must be the same set; each RAG collection must hold the
documents and chunks of `rag.jsonl`. `{ok, mismatches: [...], counts}`.
What needs the running app (MCP backends answering, jobs firing, backup) is
checked after the first start, not here.
"""
from __future__ import annotations

from clodia_common import paths

from . import mapping
from .bundle import open_bundle


def run(bundle_path: str, *, rag: bool = True) -> dict:
    mismatches: list[str] = []
    counts: dict = {"parts": {}}
    with open_bundle(bundle_path) as b:
        targets = [p["target"] for p in b.parts]
        for part in b.parts:
            expected = present = 0
            for m in b.members(part):
                if not m.isfile():
                    continue
                from .bundle import safe_rel
                rel = safe_rel(m.name)
                full = part["target"].rstrip("/") + ("/" + rel if rel else "")
                if mapping.owner_part(full, targets) != part["target"]:
                    continue
                dest = mapping.destination(full)
                if dest is None:
                    continue
                expected += 1
                if full.startswith(mapping.SHARED_LOCAL) or full in mapping.REWRITTEN:
                    present += dest.exists()
                    continue
                if not dest.is_file():
                    mismatches.append(f"mancante: {full} → {dest}")
                elif dest.stat().st_size != m.size:
                    mismatches.append(f"dimensione diversa: {full} ({m.size} B) → {dest}")
                else:
                    present += 1
            counts["parts"][part["target"]] = {"expected": expected, "present": present}
        src_topics = set(b.survey().get("topics") or [])
        root = paths.topics_store()
        dst_topics = {f"{m.parent.parent.name}/{m.parent.name}"
                      for m in root.glob("*/*/meta.json")} if root.is_dir() else set()
        for t in sorted(src_topics - dst_topics):
            mismatches.append(f"topic mancante: {t}")
        counts["topics"] = {"source": len(src_topics), "native": len(dst_topics)}
        want = b.survey().get("rag_rows") or {}
        if rag and want:
            from ..rag import local
            have = {c["collection"]: c for c in local.list_collections()}
            for col, n in sorted(want.items()):
                h = have.get(col) or {}
                if (h.get("documents"), h.get("chunks")) != (n["documents"], n["chunks"]):
                    mismatches.append(f"RAG {col}: {h.get('documents')} doc / {h.get('chunks')} "
                                      f"chunk, attesi {n['documents']} / {n['chunks']}")
            counts["rag"] = {c: {"documents": (have.get(c) or {}).get("documents"),
                                 "chunks": (have.get(c) or {}).get("chunks")} for c in want}
    return {"ok": not mismatches, "mismatches": mismatches, "counts": counts}
