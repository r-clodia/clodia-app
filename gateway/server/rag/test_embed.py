"""#769 — the real model: dim 384, unit norm, the e5 prefixes, paraphrase
closer than unrelated. Needs the downloaded model: `CLODIA_TEST_E5_DIR`
pointing at a directory with `model.onnx` and `tokenizer.json`."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from . import embed

E5 = os.environ.get("CLODIA_TEST_E5_DIR")


@unittest.skipUnless(E5 and os.path.isfile(os.path.join(E5, "model.onnx")),
                     "set CLODIA_TEST_E5_DIR to the downloaded e5-small model")
class EmbedTests(unittest.TestCase):
    def setUp(self):
        p = patch.dict(os.environ, {"CLODIA_RAG_MODEL_DIR": E5})
        p.start()
        self.addCleanup(p.stop)

    def test_shape_norm_and_meaning(self):
        import numpy as np
        v = embed.encode(["Il contributo massimo per le PMI è del 70%.",
                          "La sovvenzione non supera il 70 per cento per le piccole imprese.",
                          "Domani piove a Cagliari."], "passage")
        self.assertEqual(v.shape, (3, 384))
        np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
        self.assertGreater(float(v[0] @ v[1]), float(v[0] @ v[2]))

    def test_the_prefix_is_applied(self):
        import numpy as np
        q, p = embed.encode_one("contributo PMI", "query"), embed.encode_one("contributo PMI", "passage")
        self.assertFalse(np.allclose(q, p))
        with self.assertRaises(ValueError):
            embed.encode(["x"], "other")


@unittest.skipUnless(E5 and os.path.isfile(os.path.join(E5, "model.onnx")),
                     "set CLODIA_TEST_E5_DIR to the downloaded e5-small model")
class ParaphraseSearchTests(unittest.TestCase):
    """The acceptance case: ingest, then a paraphrased Italian query finds it first."""

    def test_a_paraphrase_finds_the_chunk_first(self):
        import tempfile
        from . import local
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {"CLODIA_RAG_MODEL_DIR": E5, "CLODIA_HOME": home}):
            local.ingest_text("c", "bando", "1", text=(
                "Il contributo massimo concedibile alle piccole e medie imprese è pari al "
                "70 per cento delle spese ammissibili."))
            local.ingest_text("c", "meteo", "1", text="Domani pioggia intensa a Cagliari.")
            local.ingest_text("c", "orari", "1", text="Gli uffici aprono alle nove.")
            hits = local.search("che percentuale dei costi finanziano alle PMI?", k=3,
                                collection="c")["results"]
        self.assertEqual(hits[0]["name"], "bando")


class NotReadyTests(unittest.TestCase):
    def test_no_model_is_model_not_ready(self):
        with patch.dict(os.environ, {"CLODIA_RAG_MODEL_DIR": "/nonexistent/e5"}):
            embed._loaded.clear()
            with self.assertRaises(embed.ModelNotReady):
                embed.encode(["x"])
