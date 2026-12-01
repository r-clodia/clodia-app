"""clodia-platform#781 (owner, 1 Dec 2026): opencode is quarantined, and the
Segretario runs Haiku on Claude Team and AWS Bedrock EU.

Every provider whose runtime is opencode (scaleway, generic-openai) is out of
the selection, as if paused, whatever the paused-providers file says; resuming
it does not lift the quarantine.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from . import providers as P

SEED = Path(__file__).resolve().parents[2] / "catalogs/packs/base-pack/agents/segretario/agent.yaml"


class QuarantineTests(unittest.TestCase):
    def setUp(self):
        self._p = [patch.object(P, "_load_paused", lambda: set())]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in self._p:
            p.stop()

    def test_opencode_providers_are_quarantined(self):
        self.assertIn("opencode", P.QUARANTINED_SDKS)
        for pid in ("scaleway", "generic-openai"):
            self.assertEqual(P.provider_sdk(pid), "opencode", pid)
            self.assertTrue(P.provider_quarantined(pid), pid)
            self.assertTrue(P.provider_paused(pid), pid)
        for pid in ("claude-team", "aws-region-eu", "anthropic-api"):
            self.assertFalse(P.provider_quarantined(pid), pid)
            self.assertFalse(P.provider_paused(pid), pid)

    def test_a_quarantined_provider_is_never_chosen(self):
        connected = {"scaleway", "aws-region-eu"}
        self.assertEqual(
            P.effective_provider(["scaleway", "aws-region-eu"], None, "claude", connected,
                                 model="claude-haiku-4-5",
                                 provider_models={"scaleway": "gemma-4-26b-a4b-it"}),
            "aws-region-eu")
        self.assertIsNone(P.effective_provider(["scaleway"], None, "opencode", {"scaleway"},
                                               model="gemma-4-26b-a4b-it"))
        # Even when an admin selected it by hand.
        self.assertIsNone(P.effective_provider(["scaleway"], None, "opencode", {"scaleway"},
                                               model="gemma-4-26b-a4b-it", override="scaleway"))
        self.assertIsNone(P.effective_provider_for_tier(["scaleway"], None, "opencode", {"scaleway"},
                                                        "SEAL-0", model="gemma-4-26b-a4b-it"))

    def test_a_live_session_on_a_quarantined_provider_is_not_usable(self):
        with patch.object(P, "connected_provider_ids", lambda: {"scaleway"}):
            self.assertFalse(P.provider_usable_for_tier("scaleway", "SEAL-0"))

    def test_resume_does_not_lift_it(self):
        with patch.object(P, "_save_paused", lambda s: None):
            P.resume_provider("scaleway")
        self.assertTrue(P.provider_paused("scaleway"))


class SegretarioSeedTests(unittest.TestCase):
    def test_haiku_on_team_and_bedrock(self):
        seed = yaml.safe_load(SEED.read_text())
        self.assertEqual(seed["agent_sdk"], "claude")
        self.assertEqual(seed["model"], "claude-haiku-4-5")
        self.assertEqual(seed["providers"], ["claude-team", "aws-region-eu"])
        for pid in seed["providers"]:
            self.assertFalse(P.provider_quarantined(pid), pid)
            self.assertTrue(P.provider_supports_model(pid, seed["model"]), pid)


if __name__ == "__main__":
    unittest.main()
