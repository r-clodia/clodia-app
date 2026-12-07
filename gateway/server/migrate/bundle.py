"""A bundle written by `packaging/migrate/export-compose.sh`: an outer tar with
`manifest.json`, `parts/part-NN.tar` (one per mount) and `rag.jsonl`."""
from __future__ import annotations

import hashlib
import json
import tarfile
from contextlib import contextmanager
from pathlib import PurePosixPath

FORMAT = "clodia-compose-export/1"


class BundleError(ValueError):
    pass


@contextmanager
def open_bundle(path):
    with tarfile.open(path, "r:") as outer:
        yield Bundle(outer)


def safe_rel(name: str) -> str | None:
    """A member name inside a part, as a relative POSIX path; None when it
    would leave the part (absolute, `..`)."""
    p = PurePosixPath(name)
    parts = [x for x in p.parts if x not in ("", ".")]
    if p.is_absolute() or ".." in parts:
        return None
    return "/".join(parts)


class Bundle:
    def __init__(self, outer: tarfile.TarFile) -> None:
        self.outer = outer
        try:
            self.manifest = json.load(outer.extractfile("manifest.json"))
        except KeyError as e:
            raise BundleError("manifest.json assente: non è un export di Clodia") from e
        if self.manifest.get("format") != FORMAT:
            raise BundleError(f"formato {self.manifest.get('format')!r}, atteso {FORMAT}")

    @property
    def parts(self) -> list[dict]:
        return list(self.manifest.get("parts") or [])

    def survey(self) -> dict:
        return self.manifest.get("survey") or {}

    def _raw(self, part: dict):
        return self.outer.extractfile(part["file"])

    def check(self) -> None:
        """sha256 of every part, and its file count and bytes, as the manifest says."""
        for part in self.parts:
            h = hashlib.sha256()
            f = self._raw(part)
            for blk in iter(lambda: f.read(1 << 20), b""):
                h.update(blk)
            if h.hexdigest() != part["sha256"]:
                raise BundleError(f"{part['target']}: sha256 diverso dal manifest")
            files = size = 0
            for m in self.members(part):
                if m.isfile():
                    files += 1
                    size += m.size
            if (files, size) != (part["files"], part["bytes"]):
                raise BundleError(f"{part['target']}: {files} file / {size} B, il manifest dice "
                                  f"{part['files']} / {part['bytes']}")

    def members(self, part: dict):
        with tarfile.open(fileobj=self._raw(part), mode="r:") as t:
            for m in t:
                yield m

    def iter_files(self, part: dict):
        """(relative path, TarInfo, file object) for each regular file of a part."""
        with tarfile.open(fileobj=self._raw(part), mode="r:") as t:
            for m in t:
                if m.isfile():
                    rel = safe_rel(m.name)
                    if rel is None:
                        raise BundleError(f"{part['target']}: percorso non ammesso {m.name!r}")
                    yield rel, m, t.extractfile(m)

    def rag_rows(self):
        try:
            f = self.outer.extractfile("rag.jsonl")
        except KeyError:
            return
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)
