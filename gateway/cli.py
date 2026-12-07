#!/usr/bin/env python3
"""mcp-tools-server CLI — start a stdio MCP server for a given agent."""
import argparse
import os
import sys
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL_ROOT))

from server import __version__  # noqa: E402

POLICY_PATH = TOOL_ROOT / "POLICY.md"


def rag_main(argv: list[str]) -> int:
    """`cli.py rag import-jsonl <file>…` and `cli.py rag reembed [--collection X]`
    (clodia-platform#769). They need the model downloaded (enable built-in RAG
    first) and `CLODIA_HOME`."""
    import json
    p = argparse.ArgumentParser(prog="cli.py rag", description="The built-in RAG engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import-jsonl", help="re-embed a rag-search /export dump")
    imp.add_argument("files", nargs="+")
    re_ = sub.add_parser("reembed", help="recompute vectors made with another model")
    re_.add_argument("--collection")
    args = p.parse_args(argv)
    from server.rag import local, model
    if not model.ready():
        print(f"modello non pronto ({model.state()}): abilita il RAG integrato prima",
              file=sys.stderr)
        return 2
    if args.cmd == "import-jsonl":
        def rows():
            for path in args.files:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            yield json.loads(line)
        out = local.import_rows(rows(), log=lambda m: print(m, file=sys.stderr))
    else:
        out = local.reembed(args.collection, log=lambda m: print(m, file=sys.stderr))
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def migrate_main(argv: list[str]) -> int:
    """`cli.py migrate import|verify|compare` (clodia-platform#758): a compose
    export (`packaging/migrate/export-compose.sh`) into this data directory.
    Prints a JSON report; exit 0 when it is clean."""
    import json
    import tempfile
    p = argparse.ArgumentParser(prog="cli.py migrate", description="Compose → native install.")
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="import a bundle (the app must be closed)")
    imp.add_argument("bundle")
    imp.add_argument("--topics-only", action="store_true",
                     help="only topics not present yet (decision rule 8)")
    imp.add_argument("--dry-run", action="store_true",
                     help="into a temporary data directory, then verify; nothing real is touched")
    imp.add_argument("--no-rag", action="store_true", help="skip the RAG re-embedding")
    imp.add_argument("--pack-envs", action="store_true",
                     help="build every pack's environment now (else at the first start)")
    ver = sub.add_parser("verify", help="compare the data directory with the bundle")
    ver.add_argument("bundle")
    ver.add_argument("--no-rag", action="store_true")
    cmp_ = sub.add_parser("compare", help="decision rule 8 on two bundles")
    cmp_.add_argument("a")
    cmp_.add_argument("b")
    args = p.parse_args(argv)
    from server.migrate import compare, importer, verify

    def say(m):
        print(m, file=sys.stderr)
    if args.cmd == "compare":
        print(json.dumps(compare.run(args.a, args.b), indent=2))
        return 0
    if args.cmd == "verify":
        out = verify.run(args.bundle, rag=not args.no_rag)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out["ok"] else 1
    tmp = None
    if args.dry_run:
        tmp = tempfile.mkdtemp(prefix="clodia-migrate-dry-")
        # HOME too: ~/ClodiaShared of the dry run stays inside the temp dir.
        os.environ.update(CLODIA_HOME=os.path.join(tmp, "Clodia"), HOME=tmp)
        say(f"dry run in {tmp}")
    try:
        try:
            out = importer.run(args.bundle, topics_only=args.topics_only, rag=not args.no_rag,
                               pack_envs=args.pack_envs, log=say)
        except Exception as e:  # noqa: BLE001 — a refusal is a report, not a traceback
            print(json.dumps({"ok": False, "error": importer.refuse_reason(e)}, indent=2,
                             ensure_ascii=False))
            return 2
        if not args.topics_only:
            out["verify"] = verify.run(args.bundle, rag=not args.no_rag)
        out["ok"] = out.get("verify", {}).get("ok", True)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out["ok"] else 1
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    if sys.argv[1:2] == ["migrate"]:
        return migrate_main(sys.argv[2:])
    if sys.argv[1:2] == ["rag"]:
        return rag_main(sys.argv[2:])
    p = argparse.ArgumentParser(
        prog="mcp-tools-server",
        description="MCP stdio server exposing controlled tools to Clodia-family agents.",
    )
    p.add_argument("--version", action="version", version=f"mcp-tools-server {__version__}")
    p.add_argument("--policy", action="store_true", help="Print operational policy and exit")
    p.add_argument("--agent", help="Agent name (overrides MCP_AGENT_NAME env var) — solo stdio")
    p.add_argument("--http", action="store_true",
                   help="Avvia il microservizio MCP via HTTP (multi-agente, auth ckt1) invece dello stdio")
    p.add_argument("--host", default="0.0.0.0", help="Host HTTP (default 0.0.0.0)")
    p.add_argument("--port", type=int, default=7849, help="Porta HTTP (default 7849)")
    args = p.parse_args()

    if args.policy:
        print(POLICY_PATH.read_text())
        return 0

    if args.http:
        # Modalità microservizio: identità per-richiesta dal token, niente --agent.
        from server.http_app import run_http
        run_http(host=args.host, port=args.port)
        return 0

    if args.agent:
        os.environ["MCP_AGENT_NAME"] = args.agent

    import asyncio
    from server.main import main as run_server
    asyncio.run(run_server())
    return 0


if __name__ == "__main__":
    sys.exit(main())
