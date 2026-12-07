"""A bundle in the format of `export-compose.sh`, built in memory, and a temp
CLODIA_HOME/HOME for the import tests (#758)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in files.items():
            info = tarfile.TarInfo("./" + name)
            info.size = len(data)
            info.mtime = 1_790_000_000
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def make_bundle(path: Path, parts: dict[str, dict[str, bytes]], *, host="terra",
                last_chat=1_790_000_000.0, rag: list[dict] | None = None,
                topics: list[str] | None = None) -> Path:
    entries, man_parts = {}, []
    for i, (target, files) in enumerate(parts.items(), 1):
        data = _tar(files)
        name = f"parts/part-{i:02d}.tar"
        entries[name] = data
        man_parts.append({"file": name, "target": target, "kind": "volume", "source": f"v{i}",
                          "files": len(files), "bytes": sum(len(v) for v in files.values()),
                          "sha256": hashlib.sha256(data).hexdigest()})
    if topics is None:
        topics = sorted({"/".join(k.split("/")[:2]) for k in
                         parts.get("/datadir/clodia-vault", {}) if k.startswith("topics-store/")
                         and k.endswith("/meta.json")} | {
                         "/".join(k.split("/")[1:3]) for k in parts.get("/datadir/clodia-vault", {})
                         if k.startswith("topics-store/") and k.count("/") == 3
                         and k.endswith("meta.json")})
    rag_rows = {}
    if rag:
        cur = None
        for r in rag:
            if r["type"] == "collection":
                cur = r["name"]; rag_rows[cur] = {"documents": 0, "chunks": 0}
            else:
                rag_rows[cur][r["type"] + "s"] += 1
        entries["rag.jsonl"] = "".join(json.dumps(r) + "\n" for r in rag).encode()
    manifest = {"format": "clodia-compose-export/1", "host": host, "exported_at": "now",
                "parts": man_parts, "rag": bool(rag),
                "survey": {"last_chat_activity": last_chat, "topics": topics, "seeds": [],
                           "rag_rows": rag_rows}}
    entries["manifest.json"] = json.dumps(manifest).encode()
    with tarfile.open(path, "w") as t:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return path


class MigrateHome(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "Clodia"
        p = patch.dict(os.environ, {"CLODIA_HOME": str(self.home), "HOME": str(self.root)})
        p.start()
        self.addCleanup(p.stop)
