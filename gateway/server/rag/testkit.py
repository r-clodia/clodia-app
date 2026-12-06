"""Shared by the RAG tests: a temp CLODIA_HOME and a deterministic embedder
(bag of words hashed into 384 dims), so the store is tested without the model."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import local, model


def fake_embed(texts, role="passage"):
    import numpy as np
    out = np.zeros((len(texts), model.DIM), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in re.findall(r"\w{3,}", t.lower()):
            out[i, int(hashlib.md5(w[:5].encode()).hexdigest(), 16) % model.DIM] += 1.0
        n = np.linalg.norm(out[i])
        out[i] = out[i] / n if n else out[i]
        if not n:
            out[i, 0] = 1.0
    return out


class RagHome(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for p in (patch.dict(os.environ, {"CLODIA_HOME": str(self.home)}),
                  patch.object(local, "_embed", fake_embed)):
            p.start()
            self.addCleanup(p.stop)
