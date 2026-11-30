"""Exercise the guard against independent temporary repository trees."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("check_versions.py")
ROOT = SCRIPT.parents[1]


class VersionGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path in ("versions.toml", "rust-toolchain.toml", "gateway/pyproject.toml",
                     "orchestrator/pyproject.toml", "orchestrator/uv.lock", "web/package.json",
                     ".github/workflows/ci.yml"):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, target)

    def run_guard(self):
        return subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root)],
                              text=True, capture_output=True)

    def assert_rejected(self, path, line):
        result = self.run_guard()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"{path}:{line} expected ", result.stdout)

    def replace_line(self, path, fragment, replacement):
        file = self.root / path
        lines = file.read_text().splitlines()
        index = next(i for i, line in enumerate(lines) if fragment in line)
        lines[index] = replacement
        file.write_text("\n".join(lines) + "\n")
        return index + 1

    def test_clean_tree(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_workflow_hardcoding(self):
        path = ".github/workflows/ci.yml"
        line = self.replace_line(path, "node-version:", "          node-version: '20'")
        self.assert_rejected(path, line)

    def test_python_version(self):
        path = "gateway/pyproject.toml"
        line = self.replace_line(path, "requires-python", 'requires-python = "==3.11.*"')
        self.assert_rejected(path, line)

    def test_sdk_range(self):
        path = "orchestrator/pyproject.toml"
        line = self.replace_line(path, "claude-agent-sdk", '    "claude-agent-sdk>=0.1.0",')
        self.assert_rejected(path, line)

    def test_sdk_lock_version(self):
        path = "orchestrator/uv.lock"
        file = self.root / path
        lines = file.read_text().splitlines()
        index = lines.index('name = "claude-agent-sdk"')
        lines[index + 1] = 'version = "0.0.1"'
        file.write_text("\n".join(lines) + "\n")
        self.assert_rejected(path, index + 1)

    def test_node_engines(self):
        path = "web/package.json"
        line = self.replace_line(path, '"node":', '    "node": ">=20 <21"')
        self.assert_rejected(path, line)

    def test_stray_node_version(self):
        (self.root / "web/.nvmrc").write_text("20\n")
        self.assert_rejected("web/.nvmrc", 1)

    def test_reintroduced_dockerfile(self):
        (self.root / "gateway/Dockerfile").write_text("# Old build\nFROM python:3.12\n")
        self.assert_rejected("gateway/Dockerfile", 2)
