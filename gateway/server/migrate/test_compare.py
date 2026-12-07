"""#758 — decision rule 8."""
from __future__ import annotations

from . import compare
from ._testkit import MigrateHome, make_bundle


class CompareTests(MigrateHome):
    def _pair(self, ta, tb, la=200.0, lb=100.0):
        a = make_bundle(self.root / "a.tar", {"/datadir": {"x": b"1"}}, host="terra",
                        last_chat=la, topics=ta)
        b = make_bundle(self.root / "b.tar", {"/datadir": {"x": b"1"}}, host="venere",
                        last_chat=lb, topics=tb)
        return str(a), str(b)

    def test_disjoint_topics_are_imported_topics_only(self):
        a, b = self._pair(["SEAL-1/a"], ["SEAL-1/b"])
        out = compare.run(b, a)          # order does not matter
        self.assertEqual(out["primary"]["host"], "terra")
        self.assertEqual(out["secondary_action"], "import-topics-only")
        self.assertEqual(out["commands"][-1], f"clodia-app migrate import {b} --topics-only")

    def test_overlapping_topics_archive_the_secondary(self):
        a, b = self._pair(["SEAL-1/a", "SEAL-1/c"], ["SEAL-1/c"], la=50.0, lb=90.0)
        out = compare.run(a, b)
        self.assertEqual(out["primary"]["host"], "venere")
        self.assertEqual(out["secondary_action"], "archive")
        self.assertEqual(out["common_topics"], ["SEAL-1/c"])
        self.assertEqual(len(out["commands"]), 1)
