"""#769 — `rag import-jsonl`: a rag-search /export dump re-embedded here."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from . import local
from .testkit import RagHome, fake_embed

DUMP = [
    {"type": "collection", "name": "eu-normativa", "tier": "SEAL-1", "created_at": "2026-01-01"},
    {"type": "document", "id": 7, "name": "AGA", "version": "2.0", "source_url": "https://ec/aga",
     "hash": "h1", "status": "active", "ingested_at": "2026-02-01T00:00:00+00:00",
     "provenance": "trusted", "source": None},
    {"type": "document", "id": 8, "name": "AGA", "version": "1.0", "source_url": None,
     "hash": "h0", "status": "superseded", "ingested_at": "2025-02-01T00:00:00+00:00",
     "provenance": "trusted", "source": None},
    {"type": "chunk", "id": 2, "document_id": 7, "section": "6.2", "page": 12, "ordinal": 1,
     "text": "Costi ammissibili del personale.", "embedding": "[9,9,9]"},
    {"type": "chunk", "id": 1, "document_id": 7, "section": "6.1", "page": 11, "ordinal": 0,
     "text": "Il contributo massimo è del 70 per cento.", "embedding": "[9,9,9]"},
    {"type": "chunk", "id": 3, "document_id": 8, "section": None, "page": 3, "ordinal": 0,
     "text": "Vecchia versione.", "embedding": "[9,9,9]"},
]


class ImportTests(RagHome):
    def test_a_dump_is_reembedded_with_counts_and_fields(self):
        seen = []

        def spy(texts, role="passage"):
            seen.extend(texts)
            return fake_embed(texts, role)
        with patch.object(local, "_embed", spy):
            out = local.import_rows(iter(DUMP))
        self.assertEqual(out, {"eu-normativa": {"documents": 2, "chunks": 3, "skipped": 0}})
        self.assertNotIn("[9,9,9]", seen)                 # the dump's vectors are ignored
        col = local.list_collections()[0]
        self.assertEqual((col["tier"], col["documents"], col["chunks"]), ("SEAL-1", 2, 3))
        docs = {d["version"]: d for d in local.list_documents("eu-normativa")}
        self.assertEqual(docs["1.0"]["status"], "superseded")
        self.assertEqual(docs["2.0"]["source_url"], "https://ec/aga")
        self.assertEqual(docs["2.0"]["ingested_at"], "2026-02-01T00:00:00+00:00")
        ch = local.list_chunks("eu-normativa", "AGA", "2.0")["chunks"]
        self.assertEqual([(c["ordinal"], c["section"], c["page"]) for c in ch],
                         [(0, "6.1", 11), (1, "6.2", 12)])
        hits = local.search("contributo massimo", collection="eu-normativa")["results"]
        self.assertEqual([h["version"] for h in hits][:1], ["2.0"])

    def test_it_is_idempotent(self):
        local.import_rows(iter(DUMP))
        again = local.import_rows(iter(DUMP))
        self.assertEqual(again["eu-normativa"]["skipped"], 2)
        self.assertEqual(local.list_collections()[0]["chunks"], 3)

    def test_a_malformed_dump_is_refused(self):
        with self.assertRaises(ValueError):
            local.import_rows(iter([DUMP[1]]))


class CliTests(RagHome):
    def test_the_cli_refuses_without_the_model(self):
        dump = self.home / "d.jsonl"
        dump.write_text("\n".join(json.dumps(r) for r in DUMP))
        cli = Path(__file__).resolve().parents[2] / "cli.py"
        env = {"CLODIA_HOME": str(self.home), "CLODIA_RAG_MODEL_DIR": str(self.home / "none"),
               "PATH": "/usr/bin:/bin"}
        r = subprocess.run([sys.executable, str(cli), "rag", "import-jsonl", str(dump)],
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("modello non pronto", r.stderr)
