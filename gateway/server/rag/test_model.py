"""#769 — the model download: pinned revision, both sha256 checked, nothing
in place unless both match."""
from __future__ import annotations

import hashlib
import os
import tempfile
import threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch

from . import model
from .testkit import RagHome


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_a):
        pass


class DownloadTests(RagHome):
    def setUp(self):
        super().setUp()
        site = Path(tempfile.mkdtemp(dir=self.home))
        rev = site / "rev1"
        (rev / "onnx").mkdir(parents=True)
        (rev / "onnx" / "model.onnx").write_bytes(b"onnx-bytes")
        (rev / "tokenizer.json").write_bytes(b"{}")
        self.spec = {"revision": "rev1",
                     "model_sha256_onnx": hashlib.sha256(b"onnx-bytes").hexdigest(),
                     "model_sha256_tokenizer": hashlib.sha256(b"{}").hexdigest()}
        srv = HTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.base = f"http://127.0.0.1:{srv.server_port}"
        os.environ.pop("CLODIA_RAG_MODEL_DIR", None)

    def test_a_verified_download_lands_in_the_revision_dir(self):
        with patch.object(model, "spec", lambda: self.spec):
            self.assertEqual(model.state(), "absent")
            d = model.download(self.base)
            self.assertEqual(d, self.home / "rag" / "models" / model.NAME / "rev1")
            self.assertEqual((d / "model.onnx").read_bytes(), b"onnx-bytes")
            self.assertEqual(model.state(), "ready")
            self.assertEqual(model.model_id(), f"{model.NAME}@rev1")

    def test_a_wrong_hash_leaves_nothing(self):
        bad = {**self.spec, "model_sha256_onnx": "0" * 64}
        with patch.object(model, "spec", lambda: bad):
            with self.assertRaisesRegex(RuntimeError, "sha256"):
                model.download(self.base)
            self.assertFalse(model.ready())
            self.assertEqual(list((self.home / "rag" / "models" / model.NAME).iterdir()), [])

    def test_the_pin_is_read_from_versions_toml(self):
        s = model.spec()
        self.assertRegex(s["revision"], r"^[0-9a-f]{40}$")
        self.assertRegex(s["model_sha256_onnx"], r"^[0-9a-f]{64}$")
