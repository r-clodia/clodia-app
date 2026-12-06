"""#753 — `requires.node_git`: a Node source pinned to a commit, fetched into
the pack's prefix, refused when HEAD is not the declared commit."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from server.test_753_pack_env import _Home
from server.tools import pack_runtime as pr

LOCK = {"name": "tool", "version": "1.0.0", "lockfileVersion": 3, "requires": True,
        "packages": {"": {"name": "tool", "version": "1.0.0"}}}


def _git(*args: str, cwd: Path) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


@unittest.skipUnless(shutil.which("git") and shutil.which("npm"), "needs git and npm")
class NodeGitTests(_Home):
    def setUp(self) -> None:
        super().setUp()
        repos = self.home.parent / "repos"
        work = repos / "owner" / "tool"
        (work / "pkg").mkdir(parents=True)
        (work / "pkg" / "package.json").write_text(json.dumps({"name": "tool", "version": "1.0.0"}))
        (work / "pkg" / "package-lock.json").write_text(json.dumps(LOCK))
        (work / "pkg" / "index.js").write_text("console.log('ok')\n")
        _git("init", "-q", cwd=work)
        _git("add", ".", cwd=work)
        _git("commit", "-q", "-m", "one", cwd=work)
        _git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=work)
        self.sha = _git("rev-parse", "HEAD", cwd=work)
        p = patch.dict(os.environ, {pr._GIT_BASE_ENV: f"file://{repos}"})
        p.start()
        self.addCleanup(p.stop)

    def _pack(self, ref: str) -> None:
        self.pack("p", {"pl": {"requires": {"node_git": [
            {"name": "tool", "repo": "owner/tool", "ref": ref, "path": "pkg"}]}}})

    def test_the_pinned_commit_lands_in_the_prefix(self):
        self._pack(self.sha)
        res = pr.install_pack_env("p")
        self.assertTrue(res["ok"], res.get("stderr_tail"))
        src = self.home / "packs" / "_env" / "p" / "node" / "src" / "tool"
        self.assertTrue((src / "pkg" / "index.js").is_file())
        self.assertEqual(_git("rev-parse", "HEAD", cwd=src), self.sha)

    def test_an_unknown_commit_is_refused_and_nothing_lands(self):
        self._pack("0" * 40)
        res = pr.install_pack_env("p")
        self.assertFalse(res["ok"])
        self.assertTrue(res["step"].startswith("git fetch"))
        self.assertFalse((self.home / "packs" / "_env" / "p" / "node").exists())

    def test_a_head_that_is_not_the_ref_is_refused(self):
        self._pack(self.sha)
        real = pr._run

        def lying(argv, **kw):
            if argv[-2:] == ["rev-parse", "HEAD"]:
                return {"ok": True, "returncode": 0, "stdout_tail": "f" * 40 + "\n",
                        "stderr_tail": ""}
            return real(argv, **kw)
        with patch.object(pr, "_run", lying):
            res = pr.install_pack_env("p")
        self.assertFalse(res["ok"])
        self.assertIn("non è il ref", res["stderr_tail"])
        self.assertFalse((self.home / "packs" / "_env" / "p" / "node").exists())


if __name__ == "__main__":
    unittest.main()
