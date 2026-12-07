"""#758 — verify reports what did not land."""
from __future__ import annotations

from . import importer, verify
from .test_import_map import PARTS
from ._testkit import MigrateHome, make_bundle


class VerifyTests(MigrateHome):
    def test_a_clean_import_verifies(self):
        b = make_bundle(self.root / "b.tar", PARTS, topics=["SEAL-1/acme"])
        importer.run(str(b), rag=False)
        out = verify.run(str(b), rag=False)
        self.assertTrue(out["ok"], out["mismatches"])
        self.assertEqual(out["counts"]["topics"], {"source": 1, "native": 1})

    def test_a_dropped_topic_and_file_are_reported(self):
        import shutil
        b = make_bundle(self.root / "b.tar", PARTS, topics=["SEAL-1/acme"])
        importer.run(str(b), rag=False)
        shutil.rmtree(self.home / "gateway/topics-store/SEAL-1/acme")
        out = verify.run(str(b), rag=False)
        self.assertFalse(out["ok"])
        self.assertIn("topic mancante: SEAL-1/acme", out["mismatches"])
        self.assertTrue(any(m.startswith("mancante: /datadir/clodia-vault/topics-store/SEAL-1/acme")
                            for m in out["mismatches"]))
