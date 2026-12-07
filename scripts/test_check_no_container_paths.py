"""clodia-platform#750 — the CI guard against container paths."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import check_no_container_paths as G


class GuardTests(unittest.TestCase):
    def tree(self, files: dict[str, str]) -> Path:
        tmp = Path(tempfile.mkdtemp())
        for rel, text in files.items():
            p = tmp / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return tmp

    def test_container_paths_are_found_and_routes_and_comments_are_not(self):
        root = self.tree({
            "gateway/server/a.py": 'X = "/datadir/secrets"\nY = "/clodia/channels"  # api route\n',
            "orchestrator/server/b.py": '# "/datadir" in a comment\nZ = Path("/platform-src")\nW = "/clodia"\n',
            "orchestrator/server/test_c.py": 'T = "/datadir"\n',
        })
        found = G.hits(root)
        self.assertEqual(len(found), 3, found)
        self.assertTrue(any("a.py:1" in h for h in found))
        self.assertTrue(any("b.py:2" in h for h in found))
        self.assertTrue(any("b.py:3" in h for h in found))

    def test_only_the_migration_is_exempt(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel in ("gateway/server/migrate/mapping.py", "gateway/server/other.py"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text('X = "/datadir/plugins"\n')
            found = G.hits(root)
        self.assertEqual([h.split(":")[0] for h in found], ["gateway/server/other.py"])

    def test_the_repository_is_clean(self):
        self.assertEqual(G.hits(), [])


if __name__ == "__main__":
    unittest.main()
