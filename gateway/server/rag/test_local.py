"""#769 — the built-in store: every rag-search operation, on a temp SQLite."""
from __future__ import annotations

import os
import sqlite3

from . import local, model
from .testkit import RagHome

BANDO = ("Il contributo massimo concedibile alle piccole imprese è pari al 70 per cento "
         "delle spese ammissibili.\n\nLe domande vanno presentate entro il 31 marzo.")


class StoreTests(RagHome):
    def test_ingest_search_list_chunks_export_remove_drop(self):
        r = local.ingest_text("c", "bando", "1", text=BANDO, tier="SEAL-1", url="https://x")
        self.assertEqual((r["chunks"], r["name"]), (1, "bando"))
        local.ingest_text("c", "meteo", "1", text="Domani pioggia intensa a Cagliari.")
        hits = local.search("contributo massimo piccole imprese", k=2, collection="c")["results"]
        self.assertEqual(hits[0]["name"], "bando")
        self.assertGreater(hits[0]["score"], hits[1]["score"])
        self.assertEqual(set(hits[0]), {"name", "version", "section", "page", "score", "text",
                                        "provenance", "source"})
        docs = local.list_documents("c")
        self.assertEqual([d["name"] for d in docs], ["bando", "meteo"])
        self.assertEqual(docs[0]["source_url"], "https://x")
        cols = local.list_collections()
        self.assertEqual((cols[0]["collection"], cols[0]["tier"], cols[0]["documents"],
                          cols[0]["chunks"]), ("c", "SEAL-1", 2, 2))
        ch = local.list_chunks("c", "bando")
        self.assertEqual((ch["total"], ch["version"]), (1, "1"))
        rows = list(local.export_collection("c"))
        self.assertEqual([r["type"] for r in rows], ["collection", "document", "document",
                                                     "chunk", "chunk"])
        self.assertTrue(rows[-1]["embedding"].startswith("["))
        self.assertEqual(local.remove_document("meteo", collection="c")["removed"][0]["chunks"], 1)
        self.assertEqual(local.drop_collection("c")["documents_removed"], 1)
        self.assertEqual(local.list_collections(), [])
        with sqlite3.connect(local.db_path()) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM chunks").fetchone()[0], 0)

    def test_the_collection_filter_holds(self):
        local.ingest_text("a", "bando", "1", text=BANDO)
        local.ingest_text("b", "altro", "1", text=BANDO)
        hits = local.search("contributo massimo", k=5, collection="a")["results"]
        self.assertEqual({h["name"] for h in hits}, {"bando"})

    def test_superseded_documents_are_not_searched(self):
        local.ingest_text("c", "bando", "1", text=BANDO)
        local.ingest_text("c", "bando", "2", text="Nuovo testo: contributo massimo 50 per cento.",
                          supersede=True)
        hits = local.search("contributo massimo", k=5, collection="c")["results"]
        self.assertEqual([h["version"] for h in hits], ["2"])
        statuses = {d["version"]: d["status"] for d in local.list_documents("c")}
        self.assertEqual(statuses, {"1": "superseded", "2": "active"})

    def test_reingest_replaces_the_chunks(self):
        local.ingest_text("c", "d", "1", text="primo testo")
        local.ingest_text("c", "d", "1", text="secondo testo")
        self.assertEqual(local.list_chunks("c", "d")["chunks"][0]["text"], "secondo testo")
        self.assertEqual(local.list_collections()[0]["chunks"], 1)

    def test_search_within_one_document(self):
        local.ingest_text("c", "bando", "1", text=BANDO)
        local.ingest_text("c", "meteo", "1", text="contributo massimo pioggia")
        hits = local.search("contributo massimo", k=5, doc="bando", collection="c")["results"]
        self.assertEqual({h["name"] for h in hits}, {"bando"})

    def test_create_keeps_the_tier_set_changes_it(self):
        self.assertEqual(local.create_collection("c", "SEAL-2")["tier"], "SEAL-2")
        self.assertEqual(local.create_collection("c", "SEAL-0")["tier"], "SEAL-2")
        local.set_collection_tier("c", "SEAL-3")
        self.assertEqual(local.list_collections()[0]["tier"], "SEAL-3")

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            local.ingest_text("c", "d", "1", text="   ")
        with self.assertRaises(ValueError):
            local.ingest_text("c", "d", "1", text="x", provenance="bogus")
        with self.assertRaises(LookupError):
            local.list_chunks("c", "nope")

    def test_the_db_is_private_and_where_the_layout_says(self):
        local.create_collection("c", "SEAL-0")
        self.assertEqual(local.db_path(), self.home / "rag" / "rag.db")
        self.assertEqual(os.stat(local.db_path()).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(self.home / "rag").st_mode & 0o777, 0o700)

    def test_a_stale_model_asks_for_reembedding(self):
        local.ingest_text("c", "bando", "1", text=BANDO)
        with sqlite3.connect(local.db_path()) as conn:
            conn.execute("UPDATE collections SET embed_model='old@1'")
        with self.assertRaisesRegex(local.StaleEmbeddings, "reembedding"):
            local.search("contributo", collection="c")
        self.assertEqual(local.reembed(), {"c": 1})
        self.assertEqual(local.list_collections()[0]["collection"], "c")
        self.assertEqual(local.search("contributo", collection="c")["results"][0]["name"], "bando")
        with sqlite3.connect(local.db_path()) as conn:
            self.assertEqual(conn.execute("SELECT embed_model FROM collections").fetchone()[0],
                             model.model_id())
