"""Check that build inputs agree with the versions declared at the root."""
import argparse
import json
import re
import tomllib
from pathlib import Path


def check(root):
    def read(path):
        return (root / path).read_text(encoding="utf-8")

    def toml(path):
        return tomllib.loads(read(path))

    errors = []

    def report(path, expected, found, marker="", *, line=None):
        if line is None:
            line = next((i for i, text in enumerate(read(path).splitlines(), 1)
                         if marker and marker in text), 1) if (root / path).is_file() else 1
        errors.append(f"{path}:{line} expected {expected}; found {found}")

    versions = toml("versions.toml")
    for section, field, pattern in (
        *((section, "version", r"\d+\.\d+\.\d+") for section in ("python", "node", "uv", "restic")),
        ("rust", "toolchain", r"\d+\.\d+\.\d+"),
        ("claude", "agent_sdk", r"\d+\.\d+\.\d+"),
        ("rag", "model_revision", r"[0-9a-f]{40}"),
        ("rag", "model_sha256_onnx", r"[0-9a-f]{64}"),
        ("rag", "model_sha256_tokenizer", r"[0-9a-f]{64}"),
    ):
        value = versions.get(section, {}).get(field)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            report("versions.toml", f"valid {section}.{field}", value, field)
    if errors:
        return errors

    python = versions["python"]["version"].rsplit(".", 1)[0]
    sdk = versions["claude"]["agent_sdk"]
    node = int(versions["node"]["version"].split(".")[0])
    for component in ("gateway", "orchestrator"):
        path = f"{component}/pyproject.toml"
        project = toml(path)["project"]
        expected = f"=={python}.*"
        if project.get("requires-python") != expected:
            report(path, expected, project.get("requires-python"), "requires-python")
        if component == "orchestrator":
            pin = [item for item in project["dependencies"] if re.match(r"claude-agent-sdk\b", item)]
            if pin != [f"claude-agent-sdk=={sdk}"]:
                report(path, f"claude-agent-sdk=={sdk}", pin, "claude-agent-sdk")
            lock = f"{component}/uv.lock"
            locked = [p["version"] for p in toml(lock)["package"] if p["name"] == "claude-agent-sdk"]
            if locked != [sdk]:
                report(lock, sdk, locked, 'name = "claude-agent-sdk"')

    path = "rust-toolchain.toml"
    channel = toml(path)["toolchain"].get("channel")
    if channel != versions["rust"]["toolchain"]:
        report(path, versions["rust"]["toolchain"], channel, "channel")

    tracked_tree = (root / "gateway", root / "orchestrator", root / "web", root / "app")
    import os
    for folder, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if not name.startswith(".")
                   and name not in {"node_modules", "target", "__pycache__", "build"}]
        for name in files:
            path = (Path(folder) / name).relative_to(root)
            if name in {".python-version", ".nvmrc", ".node-version"}:
                report(path, "versions.toml as the only version source", name)
            if name.startswith("Dockerfile") or name.endswith(".Dockerfile"):
                if path.parts[:2] == ("packaging", "terra"):
                    # The terra bridge (#788) builds for terra's compose stack: a
                    # Python or Node base is allowed there, at versions.toml exactly.
                    allowed = (f"python:{versions['python']['version']}-slim",
                               f"node:{versions['node']['version']}")
                    text = read(path)
                    for i, line in enumerate(text.splitlines(), 1):
                        m = re.match(r"\s*FROM\s+(?:--platform=\S+\s+)?((?:python|node):\S+)", line, re.I)
                        if m and m.group(1) not in allowed:
                            report(path, " or ".join(allowed), m.group(1), line=i)
                    for i, line in enumerate(text.splitlines(), 1):
                        m = re.match(r"\s*ARG\s+UV_VERSION=(\S+)", line)
                        if m and m.group(1) != versions["uv"]["version"]:
                            report(path, versions["uv"]["version"], m.group(1), line=i)
                elif path.as_posix() != "gateway/services/rag-search/Dockerfile":
                    for i, line in enumerate(read(path).splitlines(), 1):
                        if re.match(r"\s*FROM\s+(?:--platform=\S+\s+)?(?:python|node):", line, re.I):
                            report(path, "no Python or Node Docker base", line.strip(), line=i)
            if name == "package.json" and Path(folder) in tracked_tree:
                package = json.loads(read(path))
                engines = package.get("engines", {}).get("node")
                types = package.get("devDependencies", {}).get("@types/node")
                if (path.as_posix() == "web/package.json" or engines is not None) and engines != f">={node} <{node + 1}":
                    report(path, f">={node} <{node + 1}", engines, '"node"')
                if types is not None and not re.match(rf"\^?{node}(?:\.|$)", types):
                    report(path, f"@types/node major {node}", types, "@types/node")

    for workflow in sorted((root / ".github/workflows").glob("*.y*ml")):
        setup_uv = False
        for i, line in enumerate(workflow.read_text(encoding="utf-8").splitlines(), 1):
            if re.match(r"\s*-\s+", line):
                setup_uv = bool(re.search(r"uses:\s*astral-sh/setup-uv@", line))
            match = re.match(r"\s*(python-version|node-version|version):\s*(.+?)\s*$", line)
            if match and (match[1] != "version" or setup_uv):
                key = {"python-version": "python", "node-version": "node", "version": "uv"}[match[1]]
                expected = "${{ needs.versions.outputs." + key + " }}"
                if match[2].strip("'\"") != expected:
                    report(workflow.relative_to(root), expected, match[2], line=i)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    errors = check(parser.parse_args().root.resolve())
    if errors:
        print("\n".join(errors))
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
