"""#758 — every mapped path lands, excluded trees do not, nested mounts win."""
from __future__ import annotations

import os
import stat

from . import importer
from ._testkit import MigrateHome, make_bundle

PARTS = {
    "/datadir": {
        "data/claude-sessions/chat-1.jsonl": b"{}\n",
        "plugins/it-pack/plugin.yaml": b"name: it-pack\n",
        "packs/it-pack/pack.yaml": b"name: it-pack\n",
        "secrets/ca/ca.key": b"STALE copy shadowed by the secrets volume",
        "runtime/venv/bin/python": b"x",
        "mcp-sandbox/u1/home": b"x",
        "services/old/run.sh": b"x",
        ".db-snapshots/a.db": b"x",
        "spawns/spawn-seq.json": b"{\"n\": 9}",
        "spawns/clodia-12/scratch.txt": b"x",
        "logs/agent.log": b"log",
        "human-mcp-grants.json": b"{}",
        "datastores/p/s/i.db": b"sqlite",
    },
    "/datadir/secrets": {"ca/ca.key": b"REAL KEY", "ca/ca.crt": b"crt"},
    "/datadir/clodia-vault": {
        "store/github_pat.json": b"{\"value\": \"t\"}",
        "topics-store/SEAL-1/acme/meta.json": b"{}",
        "topics-store/SEAL-1/acme/files/a.md": b"# a",
    },
    "/datadir/agents": {"clodia/agent.yaml": b"name: clodia\n"},
    "/gateway-state": {"clodia-tools-config.yaml":
                       b"mcp_backends:\n- name: drawio\n  url: http://drawio-mcp:3001/mcp\n",
                       "eu-rag-ingest-token": b"old"},
    "/shared": {"exchanges/x.clx": b"envelope", "transfer-pub.pem": b"pub"},
    "/datadir/clodia-vault/topics-store/_shared-local": {"sub/f.txt": b"shared"},
}


class ImportMapTests(MigrateHome):
    def test_every_mapped_path_lands(self):
        b = make_bundle(self.root / "b.tar", PARTS, topics=["SEAL-1/acme"])
        out = importer.run(str(b), rag=False)
        h = self.home
        expect = {
            h / "agents/data/claude-sessions/chat-1.jsonl": b"{}\n",
            h / "plugins/it-pack/plugin.yaml": b"name: it-pack\n",
            h / "packs/it-pack/pack.yaml": b"name: it-pack\n",
            h / "gateway/secrets/ca/ca.key": b"REAL KEY",
            h / "gateway/secrets/ca/ca.crt": b"crt",
            h / "gateway/vault/store/github_pat.json": b"{\"value\": \"t\"}",
            h / "gateway/topics-store/SEAL-1/acme/files/a.md": b"# a",
            h / "seeds/clodia/agent.yaml": b"name: clodia\n",
            h / "gateway/state/clodia-tools-config.yaml": PARTS["/gateway-state"]["clodia-tools-config.yaml"],
            h / "gateway/state/human-mcp-grants.json": b"{}",
            h / "gateway/datastores/p/s/i.db": b"sqlite",
            h / "spawns/spawn-seq.json": b"{\"n\": 9}",
            h / "logs/agent.log": b"log",
            h / "transfers/transfer-pub.pem": b"pub",
            self.root / "ClodiaShared/sub/f.txt": b"shared",
        }
        for p, data in expect.items():
            with self.subTest(p=str(p)):
                self.assertEqual(p.read_bytes(), data)
        for gone in ("packs/_runtime", "runtime", "mcp-sandbox", "services", ".db-snapshots",
                     "spawns/clodia-12", "transfers/exchanges/x.clx",
                     "gateway/state/eu-rag-ingest-token", "agents/runtime"):
            with self.subTest(gone=gone):
                self.assertFalse((h / gone).exists())
        self.assertGreaterEqual(out["excluded"]["/datadir/runtime non migra"], 1)
        self.assertTrue(any("drawio-mcp" in w for w in out["warnings"]))
        self.assertTrue(any("#772" in w for w in out["warnings"]))

    def test_modes_are_the_persons(self):
        importer.run(str(make_bundle(self.root / "b.tar", PARTS)), rag=False)
        key = self.home / "gateway/secrets/ca/ca.key"
        self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(key.parent).st_mode), 0o700)

    def test_a_non_empty_data_dir_is_refused(self):
        (self.home / "seeds").mkdir(parents=True)
        with self.assertRaises(importer.ImportRefused):
            importer.run(str(make_bundle(self.root / "b.tar", PARTS)), rag=False)

    def test_a_fresh_install_is_accepted(self):
        (self.home / "logs").mkdir(parents=True)
        (self.home / "app.toml").write_text("x")
        importer.run(str(make_bundle(self.root / "b.tar", PARTS)), rag=False)

    def test_a_tampered_part_is_refused_before_anything_is_written(self):
        import tarfile, io, json
        b = make_bundle(self.root / "b.tar", PARTS)
        bad = self.root / "bad.tar"
        with tarfile.open(b) as src, tarfile.open(bad, "w") as dst:
            for m in src:
                data = src.extractfile(m).read()
                if m.name == "manifest.json":
                    man = json.loads(data)
                    man["parts"][0]["sha256"] = "0" * 64
                    data = json.dumps(man).encode()
                m.size = len(data)
                dst.addfile(m, io.BytesIO(data))
        from .bundle import BundleError
        with self.assertRaises(BundleError):
            importer.run(str(bad), rag=False)
        self.assertFalse(self.home.exists() and any(self.home.iterdir()))

    def test_clodia_shared_files_are_never_overwritten(self):
        mine = self.root / "ClodiaShared/sub/f.txt"
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b"the person's own")
        importer.run(str(make_bundle(self.root / "b.tar", PARTS)), rag=False)
        self.assertEqual(mine.read_bytes(), b"the person's own")

    def test_unsafe_member_names_are_refused(self):
        b = make_bundle(self.root / "b.tar", {"/datadir": {"../escape.txt": b"x"}})
        from .bundle import BundleError
        with self.assertRaises(BundleError):
            importer.run(str(b), rag=False)
        self.assertFalse((self.root / "escape.txt").exists())


class TopicsOnlyTests(MigrateHome):
    def test_only_new_topics_and_no_minutes(self):
        first = make_bundle(self.root / "a.tar", PARTS, topics=["SEAL-1/acme"])
        importer.run(str(first), rag=False)
        other = make_bundle(self.root / "o.tar", {
            "/datadir/clodia-vault": {
                "topics-store/SEAL-1/acme/meta.json": b"{\"other\": 1}",
                "topics-store/SEAL-2/beta/meta.json": b"{}",
                "topics-store/SEAL-2/beta/minutes/m.md": b"m",
                "topics-store/SEAL-2/beta/files/b.md": b"b",
                "store/other_cred.json": b"{}"},
            "/datadir": {"data/x.json": b"{}"}}, topics=["SEAL-1/acme", "SEAL-2/beta"])
        out = importer.run(str(other), topics_only=True, rag=False)
        ts = self.home / "gateway/topics-store"
        self.assertEqual((ts / "SEAL-1/acme/meta.json").read_bytes(), b"{}")
        self.assertTrue((ts / "SEAL-2/beta/files/b.md").is_file())
        self.assertFalse((ts / "SEAL-2/beta/minutes").exists())
        self.assertFalse((self.home / "gateway/vault/store/other_cred.json").exists())
        self.assertEqual(out["topics_imported"], ["SEAL-2/beta"])
        self.assertEqual(out["topics_skipped"], ["SEAL-1/acme"])


class RagImportTests(MigrateHome):
    def test_rag_rows_are_reembedded_and_builtin_is_switched_on(self):
        from unittest.mock import patch
        import yaml
        from ..rag import local, model
        from ..rag.testkit import fake_embed
        from . import verify
        rows = [{"type": "collection", "name": "eu-normativa", "tier": "SEAL-0"},
                {"type": "document", "id": 1, "name": "AGA", "version": "2", "status": "active",
                 "provenance": "trusted"},
                {"type": "chunk", "id": 1, "document_id": 1, "ordinal": 0, "text": "contributo",
                 "embedding": "[0]"}]
        b = make_bundle(self.root / "b.tar", PARTS, rag=rows, topics=["SEAL-1/acme"])
        with patch.object(local, "_embed", fake_embed), patch.object(model, "ready", lambda: True):
            out = importer.run(str(b))
            self.assertEqual(out["rag"], {"eu-normativa": {"documents": 1, "chunks": 1, "skipped": 0}})
            v = verify.run(str(b)); self.assertTrue(v["ok"], v["mismatches"])
        cfg = yaml.safe_load((self.home / "gateway/state/clodia-tools-config.yaml").read_text())
        self.assertTrue(cfg["rag"]["builtin"])
        self.assertEqual(cfg["mcp_backends"][0]["name"], "drawio")    # the rest is kept
