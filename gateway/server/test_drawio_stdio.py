"""#763 — drawio-mcp as a Node stdio backend of it-pack.

The real thing, end to end: `pack_runtime` fetches jgraph/drawio-mcp at the
pinned commit through `requires.node_git` (github.com and the npm registry),
and the gateway's own stdio path (`proxy._session`) starts it from the pack's
prefix. Skipped without `node`/`npm`/`git`, or with `CLODIA_TEST_OFFLINE=1`.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from server import proxy
from server.test_753_pack_env import _Home
from server.tools import pack_runtime as pr

#: mcp-app-server 1.1.1: the first release whose stdio mode keeps stdout clean.
REF = "3398377f740d47faa0245b107b886e856fa3930f"
CAPTURED = Path(__file__).parent / "testdata" / "drawio-tools-1.0.6.json"
SERVER = {"command": "node",
          "args": ["${CLODIA_PACK_ENV}/node/src/drawio-mcp/mcp-app-server/src/index.js", "--stdio"],
          "env": {"DRAWIO_ICON_SERVICE_URL": "off", "NODE_ENV": "production"}}
XML = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
       '<mxCell id="lambda-1" value="fn" style="rounded=1;" vertex="1" parent="1">'
       '<mxGeometry x="10" y="10" width="80" height="40" as="geometry"/></mxCell>'
       '</root></mxGraphModel>')


@unittest.skipUnless(all(shutil.which(b) for b in ("node", "npm", "git"))
                     and os.environ.get("CLODIA_TEST_OFFLINE") != "1",
                     "needs node, npm, git and the network")
class DrawioStdioTests(_Home):
    @classmethod
    def setUpClass(cls) -> None:
        cls.expected = [t["name"] for t in json.loads(CAPTURED.read_text())["tools"]]

    def setUp(self) -> None:
        super().setUp()
        self.pack("it-pack", {"it-pack": {
            "requires": {"node_git": [{"name": "drawio-mcp", "repo": "jgraph/drawio-mcp",
                                       "ref": REF, "path": "mcp-app-server"}]},
            "mcp_servers": {"drawio": SERVER}}})
        res = pr.install_pack_env("it-pack")
        self.assertTrue(res["ok"], f"{res.get('step')}: {res.get('stderr_tail')}")
        self.backend = {"name": "drawio", "transport": "stdio", "pack": "it-pack", **SERVER}

    def test_stdout_is_only_json_rpc(self):
        cmd, args, env = pr.resolve_stdio(self.backend, SERVER["command"], SERVER["args"],
                                          {**pr.backend_env(self.backend), **SERVER["env"]})
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "t", "version": "0"}}}
        out = subprocess.run([shutil.which("node", path=env["PATH"]) or cmd, *args],
                             input=json.dumps(init) + "\n", env=env, text=True,
                             capture_output=True, timeout=60).stdout
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertTrue(lines)
        for ln in lines:
            self.assertEqual(json.loads(ln)["jsonrpc"], "2.0")

    def test_tools_match_terra_and_both_calls_work(self):
        async def go():
            with patch.object(proxy, "_resolve_secrets", lambda b: b):
                async with proxy._session(self.backend) as s:
                    names = [t.name for t in (await s.list_tools()).tools]
                    found = await s.call_tool("search_shapes", {"query": "aws lambda"})
                    made = await s.call_tool("create_diagram", {"xml": XML})
                    return names, found, made
        names, found, made = asyncio.run(go())
        self.assertEqual(sorted(names), sorted(self.expected))
        shapes = json.loads(found.content[0].text)
        self.assertTrue(shapes and all("style" in s for s in shapes))
        self.assertIn("lambda-1", json.dumps(made.model_dump(mode="json")))


if __name__ == "__main__":
    unittest.main()
