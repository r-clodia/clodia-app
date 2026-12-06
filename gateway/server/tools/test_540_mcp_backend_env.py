"""#540 — a pack's MCP server process gets an environment BUILT FROM ZERO,
never the gateway's own (`CLODIA_ORCHESTRATOR_SECRET`, `CLODIA_VAULT_DIR`, …)."""
from __future__ import annotations

import ast
import asyncio
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from . import pack_runtime

GATEWAY_ENV = {
    "PATH": "/usr/local/bin:/usr/bin", "HOME": "/root", "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8", "CLODIA_HOME": "/home/x/Clodia",
    "CLODIA_ORCHESTRATOR_SECRET": "top-secret", 
    "ANTHROPIC_API_KEY": "sk-x", "GITHUB_TOKEN": "ghp_x", "SOMETHING_NEW": "?",
}


class BackendEnvTests(unittest.TestCase):
    def test_secrets_never_cross(self):
        env = pack_runtime.backend_env({}, GATEWAY_ENV)
        for k in ("CLODIA_ORCHESTRATOR_SECRET", "CLODIA_VAULT_DIR", "ANTHROPIC_API_KEY",
                  "GITHUB_TOKEN", "SOMETHING_NEW"):
            self.assertNotIn(k, env)
        self.assertNotIn("top-secret", repr(env))

    def test_what_a_process_needs_does(self):
        env = pack_runtime.backend_env({}, GATEWAY_ENV)
        for k in ("HOME", "LANG", "LC_ALL", "CLODIA_HOME"):
            self.assertEqual(env[k], GATEWAY_ENV[k])
        self.assertTrue(env["PATH"].endswith("/usr/local/bin:/usr/bin"))
        self.assertIn("_env/_admin/env/bin", env["PATH"])     # #753

    def test_the_proxy_starts_stdio_backends_with_it(self):
        """The real call site: the gateway's secret is in os.environ, the
        backend's declared env is added on top, nothing else."""
        from .. import proxy
        seen = {}

        @asynccontextmanager
        async def fake_stdio(params):
            seen["env"] = dict(params.env or {})
            raise RuntimeError("stop here")
            yield  # pragma: no cover

        b = {"name": "demo", "transport": "stdio", "command": "python3",
             "args": ["x.py"], "env": {"DEMO_KEY": "declared"}}
        with patch.dict("os.environ", {"CLODIA_ORCHESTRATOR_SECRET": "top-secret"}), \
                patch.object(proxy, "_resolve_secrets", lambda b: b), \
                patch.object(proxy, "stdio_client", fake_stdio):
            async def go():
                async with proxy._session(b):
                    pass
            with self.assertRaises(RuntimeError):
                asyncio.run(go())
        self.assertNotIn("CLODIA_ORCHESTRATOR_SECRET", seen["env"])
        self.assertEqual(seen["env"]["DEMO_KEY"], "declared")

    def test_the_installers_get_no_secret_either(self):
        """Review of #414: setup.py and npm scripts are pack code too."""
        env = dict(GATEWAY_ENV, PIP_INDEX_URL="https://pypi.example/simple",
                   UV_INDEX_URL="https://uv.example/simple",
                   npm_config_registry="https://npm.example/", PYTHONPATH="/x")
        with patch.dict("os.environ", env, clear=True):
            inst = pack_runtime._installer_env()
        for k in ("CLODIA_ORCHESTRATOR_SECRET", "CLODIA_VAULT_DIR", "ANTHROPIC_API_KEY",
                  "GITHUB_TOKEN", "SOMETHING_NEW", "PYTHONPATH"):
            self.assertNotIn(k, inst)
        self.assertEqual(inst["PIP_INDEX_URL"], "https://pypi.example/simple")
        self.assertEqual(inst["UV_INDEX_URL"], "https://uv.example/simple")
        self.assertEqual(inst["npm_config_registry"], "https://npm.example/")
        self.assertEqual(inst["npm_config_cache"], "/home/x/Clodia/cache/npm")

    def test_the_pack_runtime_never_copies_the_gateways_environment(self):
        src = Path(pack_runtime.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        copies = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                if (isinstance(f, ast.Attribute) and f.attr == "copy"
                        and isinstance(f.value, ast.Attribute) and f.value.attr == "environ"):
                    copies.append(node.lineno)
                if (isinstance(f, ast.Name) and f.id == "dict" and node.args
                        and isinstance(node.args[0], ast.Attribute)
                        and node.args[0].attr == "environ"):
                    copies.append(node.lineno)
        self.assertEqual(copies, [], "build the environment from the allowlist")


if __name__ == "__main__":
    unittest.main()
