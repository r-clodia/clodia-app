"""#789 — a first-party pack's update source is the one the running code
declares, not the one its installed manifest kept: base-pack moved from
clodia-logic to clodia-app, terra's copy kept clodia-logic, and Update found
nothing newer."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from . import pack_import, packs


def _manifest(d: Path, repo: str, first_party: bool = True) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "pack.yaml").write_text(yaml.safe_dump({
        "name": d.name, "version": "1.0.0", "first_party": first_party,
        "upstream": {"repo": repo, "path": f"catalogs/packs/{d.name}", "ref": "main"}}))
    return d / "pack.yaml"


class FirstPartyUpstreamTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix="up-"))
        self.data, self.bundle = root / "data", root / "bundle"
        p = [patch.object(pack_import, "PACKS_META_DIR", self.data),
             patch.object(packs, "workspace_path", lambda rel: self.bundle / rel)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def up(self, name):
        return (packs._pack_upstream(name) or {}).get("repo")

    def test_a_first_party_pack_follows_the_bundled_source(self):
        _manifest(self.data / "base-pack", "r-clodia/clodia-logic")
        _manifest(self.bundle / "catalogs/packs/base-pack", "r-clodia/clodia-app")
        self.assertEqual(self.up("base-pack"), "r-clodia/clodia-app")

    def test_a_third_party_pack_keeps_its_installed_source(self):
        _manifest(self.data / "acme-pack", "acme/packs", first_party=False)
        _manifest(self.bundle / "catalogs/packs/acme-pack", "r-clodia/clodia-app")
        self.assertEqual(self.up("acme-pack"), "acme/packs")

    def test_a_bundle_not_first_party_does_not_win(self):
        _manifest(self.data / "base-pack", "r-clodia/clodia-logic")
        _manifest(self.bundle / "catalogs/packs/base-pack", "r-clodia/clodia-app", first_party=False)
        self.assertEqual(self.up("base-pack"), "r-clodia/clodia-logic")

    def test_no_bundle_the_installed_source(self):
        _manifest(self.data / "base-pack", "r-clodia/clodia-logic")
        self.assertEqual(self.up("base-pack"), "r-clodia/clodia-logic")

    def test_the_shipped_base_pack_points_at_clodia_app(self):
        shipped = Path(__file__).resolve().parents[2] / "catalogs/packs/base-pack/pack.yaml"
        up = yaml.safe_load(shipped.read_text())["upstream"]
        self.assertEqual((up["repo"], up["path"]), ("r-clodia/clodia-app", "orchestrator/catalogs/packs/base-pack"))
        self.assertTrue(packs._valid_upstream({**up, "ref": up["ref"]}))


if __name__ == "__main__":
    unittest.main()
