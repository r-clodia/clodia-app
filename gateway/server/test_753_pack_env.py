"""#753 — every pack gets its own Python env and Node prefix.

A fake `uv` (`CLODIA_UV`) builds venvs whose site-packages hold one
`.dist-info` per spec, the version taken from the spec, so two packs with
conflicting `mcp` pins can be told apart without a network. `UV_FAKE_FAIL`
(an installer variable, it crosses `_installer_env`) makes `pip sync` fail
on a spec. A real-`uv` case runs only with `CLODIA_TEST_REAL_UV=1`.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from server import proxy
from server.tools import pack_runtime as pr

FAKE_UV = textwrap.dedent('''\
    #!{python}
    import os, re, sys
    from pathlib import Path
    a = sys.argv[1:]
    def opt(name):
        return a[a.index(name) + 1]
    if a[0] == "venv":
        d = Path(a[-1])
        (d / "bin").mkdir(parents=True)
        (d / "lib" / "python3.12" / "site-packages").mkdir(parents=True)
        (d / "bin" / "python").write_text("#!/bin/sh\\n")
        (d / "bin" / "python").chmod(0o755)
        (d / "pyvenv.cfg").write_text("relocatable = true\\n")
    elif a[:2] == ["pip", "compile"]:
        Path(opt("-o")).write_text(Path(a[-3]).read_text())
    elif a[:2] == ["pip", "sync"]:
        site = Path(opt("--python")).parent.parent / "lib" / "python3.12" / "site-packages"
        for spec in Path(a[-1]).read_text().split():
            if spec == os.environ.get("UV_FAKE_FAIL"):
                sys.stderr.write("No solution found when resolving: " + spec + "\\n")
                sys.exit(1)
            name = re.split(r"[<>=!~\\[]", spec, 1)[0]
            m = re.search(r">=([0-9.]+)", spec)
            ver = m.group(1) if m else "1.0"
            info = site / f"{{name}}-{{ver}}.dist-info"
            info.mkdir()
            (info / "METADATA").write_text(f"Metadata-Version: 2.1\\nName: {{name}}\\nVersion: {{ver}}\\n")
    else:
        sys.exit(2)
''')


class _Home(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "Clodia"
        (self.home / "plugins").mkdir(parents=True)
        (self.home / "packs").mkdir()
        uv = Path(tmp.name) / "uv"
        uv.write_text(FAKE_UV.format(python=sys.executable))
        uv.chmod(0o755)
        p = patch.dict(os.environ, {"CLODIA_HOME": str(self.home), "CLODIA_UV": str(uv),
                                    "CLODIA_RUNTIME_PYTHON": sys.executable})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("UV_FAKE_FAIL", None)

    def pack(self, name: str, plugins: dict[str, dict]) -> None:
        """`plugins` = {plugin dir: {"requires": …, "mcp_servers": …, "requirements": [...]}}."""
        import yaml
        d = self.home / "packs" / name
        d.mkdir()
        (d / "pack.yaml").write_text(yaml.safe_dump({"name": name, "plugins": sorted(plugins)}))
        for pl, meta in plugins.items():
            pd = self.home / "plugins" / pl
            (pd / "mcp").mkdir(parents=True)
            reqs = meta.pop("requirements", None)
            if reqs is not None:
                (pd / "mcp" / "requirements.txt").write_text("\n".join(reqs) + "\n")
            (pd / "plugin.yaml").write_text(yaml.safe_dump({"name": pl, **meta}))

    def site(self, pack: str) -> set[str]:
        return {p.name for p in Path(pr.site_packages(pack)[0]).iterdir()}


PY_SERVER = {"srv": {"command": "python3", "args": ["${CLAUDE_PLUGIN_ROOT}/mcp/s.py"]}}


class SeparateEnvTests(_Home):
    def test_two_packs_with_conflicting_mcp_pins_get_separate_envs(self):
        self.pack("old-pack", {"old": {"requirements": ["mcp>=1.2,<2"], "mcp_servers": PY_SERVER}})
        self.pack("new-pack", {"new": {"requirements": ["mcp>=2.0"], "mcp_servers": PY_SERVER}})
        self.assertTrue(pr.install_pack_env("old-pack")["ok"])
        self.assertTrue(pr.install_pack_env("new-pack")["ok"])
        self.assertIn("mcp-1.2.dist-info", self.site("old-pack"))
        self.assertIn("mcp-2.0.dist-info", self.site("new-pack"))
        self.assertNotIn("mcp-2.0.dist-info", self.site("old-pack"))
        self.assertTrue((self.home / "packs" / "_env" / "old-pack" / "env.lock").is_file())
        # The orchestrator's pack.yaml directory is not touched.
        self.assertEqual(sorted(p.name for p in (self.home / "packs" / "old-pack").iterdir()),
                         ["pack.yaml"])

    def test_a_python_server_gets_mcp_even_when_undeclared(self):
        self.pack("p", {"pl": {"requires": {"pip": ["Pillow>=10.0"]}, "mcp_servers": PY_SERVER}})
        self.assertEqual(pr.declared("p")["pip"], ["Pillow>=10.0", pr.DEFAULT_MCP_SPEC])

    def test_manifest_and_requirements_txt_are_both_read(self):
        self.pack("p", {"pl": {"requires": {"pip": ["Pillow>=10.0"], "npm": ["left-pad"]},
                               "requirements": ["mcp>=1.2,<2", "Pillow>=10.0"]}})
        spec = pr.declared("p")
        self.assertEqual(spec["pip"], ["Pillow>=10.0", "mcp>=1.2,<2"])
        self.assertEqual(spec["npm"], ["left-pad"])

    def test_a_second_build_is_unchanged(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        self.assertFalse(pr.install_pack_env("p")["unchanged"])
        self.assertTrue(pr.install_pack_env("p")["unchanged"])

    def test_loose_plugins_belong_to_admin(self):
        loose = self.home / "plugins" / "loose" / "mcp"
        loose.mkdir(parents=True)
        (loose / "requirements.txt").write_text("requests>=2.0\n")
        self.assertIn("requests>=2.0", pr.declared(pr.ADMIN)["pip"])


class RollbackTests(_Home):
    def test_a_failed_build_leaves_the_previous_env(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        self.assertTrue(pr.install_pack_env("p")["ok"])
        before = self.site("p")
        os.environ["UV_FAKE_FAIL"] = "broken>=9"
        res = pr.install_pip("p", ["broken>=9"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["step"], "uv pip sync")
        self.assertIn("No solution", res["stderr_tail"])
        self.assertEqual(self.site("p"), before)
        root = self.home / "packs" / "_env" / "p"
        self.assertFalse((root / ".staging").exists())
        # Not recorded: the next rebuild must not fail on it.
        self.assertFalse((root / "extra.json").exists())
        os.environ.pop("UV_FAKE_FAIL")
        self.assertTrue(pr.install_pack_env("p")["ok"])

    def test_install_pip_records_what_built(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        self.assertTrue(pr.install_pip("p", ["Pillow>=10.0"])["ok"])
        self.assertIn("Pillow-10.0.dist-info", self.site("p"))
        extra = json.loads((self.home / "packs" / "_env" / "p" / "extra.json").read_text())
        self.assertEqual(extra, {"pip": ["Pillow>=10.0"]})
        self.assertTrue(pr.install_pack_env("p")["unchanged"])


class DeclaredOnlyTests(_Home):
    def test_no_packages_builds_from_the_declarations(self):
        """#763: the verb with `packages: []` rebuilds, records nothing extra."""
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        res = pr.install_npm("p", [])
        self.assertTrue(res["ok"])
        self.assertEqual(res["packages"], [])
        self.assertIn("mcp-1.2.dist-info", self.site("p"))
        self.assertFalse((self.home / "packs" / "_env" / "p" / "extra.json").exists())


class RefusalTests(_Home):
    def test_urls_and_shell_fragments_are_refused(self):
        self.pack("p", {"pl": {}})
        for arg in ("https://example.test/pkg.whl", "mcp;touch /tmp/nope"):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                pr.install_pip("p", [arg])
        with self.assertRaises(ValueError):
            pr.install_npm("p", ["@scope/pkg;whoami"])

    def test_an_unknown_or_malformed_pack_is_refused(self):
        for pack in ("nope", "../etc", "", "A"):
            with self.subTest(pack=pack), self.assertRaises(ValueError):
                pr.install_pip(pack, ["mcp"])

    def test_node_git_wants_a_full_sha_and_a_path_inside(self):
        good = {"name": "x", "repo": "o/r", "ref": "a" * 40, "path": "pkg"}
        self.assertEqual(pr._node_git(good)["path"], "pkg")
        for bad in ({**good, "ref": "main"}, {**good, "path": "../up"},
                    {**good, "repo": "https://evil/x"}, {**good, "name": "../x"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pr._node_git(bad)


class BackendEnvTests(_Home):
    def test_no_pythonpath_and_the_pack_env_first(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        pr.install_pack_env("p")
        env = pr.backend_env({"pack": "p"}, {"PATH": "/usr/bin", "PYTHONPATH": "/gateway/site",
                                             "HOME": "/h"})
        self.assertNotIn("PYTHONPATH", env)
        root = self.home / "packs" / "_env" / "p"
        self.assertEqual(env["PATH"].split(os.pathsep)[0], str(root / "env" / "bin"))
        self.assertEqual(env["VIRTUAL_ENV"], str(root / "env"))
        self.assertTrue(env["PATH"].endswith("/usr/bin"))

    def test_unstamped_or_odd_stamps_use_admin(self):
        for b in ({}, {"pack": ""}, {"pack": "../x"}, {"pack": "_admin"}):
            with self.subTest(b=b):
                self.assertEqual(pr.pack_of(b), pr.ADMIN)
        self.assertEqual(pr.pack_of({"pack": "p"}), "p")

    def test_placeholder_and_python_resolve_to_the_pack_env(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        pr.install_pack_env("p")
        root = self.home / "packs" / "_env" / "p"
        cmd, args, env = pr.resolve_stdio(
            {"pack": "p"}, "python3", ["${CLODIA_PACK_ENV}/node/src/x/index.js"],
            {"X": "${CLODIA_PACK_ENV}/data"})
        self.assertEqual(cmd, str(root / "env" / "bin" / "python"))
        self.assertEqual(args, [f"{root}/node/src/x/index.js"])
        self.assertEqual(env["X"], f"{root}/data")

    def test_the_proxy_spawns_with_the_pack_env(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        pr.install_pack_env("p")
        seen = {}

        @asynccontextmanager
        async def fake_stdio(params):
            seen["params"] = params
            raise RuntimeError("stop here")
            yield  # pragma: no cover

        b = {"name": "demo", "transport": "stdio", "command": "python3", "pack": "p",
             "args": ["${CLODIA_PACK_ENV}/x.py"]}
        with patch.dict("os.environ", {"PYTHONPATH": "/gateway/site"}), \
                patch.object(proxy, "_resolve_secrets", lambda b: b), \
                patch.object(proxy, "stdio_client", fake_stdio):
            async def go():
                async with proxy._session(b):
                    pass
            with self.assertRaises(RuntimeError):
                asyncio.run(go())
        params = seen["params"]
        root = self.home / "packs" / "_env" / "p"
        self.assertNotIn("PYTHONPATH", params.env)
        self.assertEqual(params.command, str(root / "env" / "bin" / "python"))
        self.assertEqual(params.args, [f"{root}/x.py"])

    def test_the_placeholder_is_not_taken_for_a_credential(self):
        from server import mcp_credentials
        self.assertIn("CLODIA_PACK_ENV", mcp_credentials._RUNTIME_PLACEHOLDERS)


class ReconcileTests(_Home):
    def test_builds_prunes_and_drops_the_shared_runtime(self):
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        gone = self.home / "packs" / "_env" / "removed-pack"
        gone.mkdir(parents=True)
        legacy = self.home / "packs" / "_runtime" / "venv"
        legacy.mkdir(parents=True)
        out = pr.reconcile()
        self.assertEqual(out["built"], ["p"])
        self.assertEqual(sorted(out["removed"]), ["_runtime", "removed-pack"])
        self.assertFalse(gone.exists())
        self.assertFalse(legacy.parent.exists())
        self.assertEqual(pr.reconcile()["unchanged"], ["p"])

    def test_a_failing_pack_does_not_stop_the_others(self):
        self.pack("bad", {"b": {"requirements": ["broken>=9"]}})
        self.pack("good", {"g": {"requirements": ["mcp>=1.2,<2"]}})
        os.environ["UV_FAKE_FAIL"] = "broken>=9"
        out = pr.reconcile()
        self.assertEqual(out["built"], ["good"])
        self.assertEqual([f["pack"] for f in out["failed"]], ["bad"])


class MissingRequirementsTests(_Home):
    def test_each_pack_is_checked_against_its_own_env(self):
        self.pack("a", {"pa": {"requirements": ["Pillow>=10.0"], "mcp_servers": PY_SERVER}})
        self.pack("b", {"pb": {"requirements": ["mcp>=1.2,<2"]}})
        pr.install_pack_env("b")
        gaps = pr.missing_requirements()
        self.assertEqual(gaps, [{"pack": "a", "missing": ["Pillow>=10.0", pr.DEFAULT_MCP_SPEC],
                                 "mcp_servers": ["srv"]}])

    def test_check_command_searches_the_pack_path(self):
        self.pack("p", {"pl": {}})
        with patch.object(pr.shutil, "which", return_value="/x/foo") as which:
            res = pr.check_command("foo", "p")
        self.assertTrue(res["found"])
        self.assertIn("_env/p/env/bin", which.call_args.kwargs["path"])
        with self.assertRaises(ValueError):
            pr.check_command("rm -rf /")


@unittest.skipUnless(os.environ.get("CLODIA_TEST_REAL_UV") == "1" and shutil.which("uv"),
                     "set CLODIA_TEST_REAL_UV=1 with uv on PATH (needs the network)")
class RealUvTests(_Home):
    def test_a_real_env_has_no_gateway_path(self):
        os.environ["CLODIA_UV"] = shutil.which("uv")
        self.pack("p", {"pl": {"requirements": ["mcp>=1.2,<2"]}})
        res = pr.install_pack_env("p")
        self.assertTrue(res["ok"], res["stderr_tail"])
        import subprocess
        env = pr.backend_env({"pack": "p"})
        out = subprocess.run([res["python"], "-c", "import sys, mcp; print(sys.path)"],
                             env=env, capture_output=True, text=True, check=True).stdout
        gateway = str(Path(__file__).resolve().parents[1])
        self.assertNotIn(gateway, out)


if __name__ == "__main__":
    unittest.main()
