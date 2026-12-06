"""#769 — one engine per collection: a listed collection goes to its remote
(token from the vault, never shown), the rest to the built-in engine."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from ..tools import eu_corpus
from . import model, router
from .testkit import RagHome

TOKEN = "s3cret-remote-token"


class _FakeRagSearch(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *_a):
        pass

    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.seen.append((self.path, self.headers.get("Authorization")))
        if self.path.startswith("/search"):
            self._send({"query": "q", "results": [{"name": "remote-doc", "score": 0.9}]})
        elif self.path.startswith("/collections"):
            self._send({"collections": [{"collection": "eu-normativa", "tier": "SEAL-0"},
                                        {"collection": "unlisted", "tier": "SEAL-0"}]})
        elif self.path.startswith("/health"):
            self._send({"status": "ok"})
        else:
            self._send({})


class RouterTests(RagHome):
    def setUp(self):
        super().setUp()
        _FakeRagSearch.seen = []
        self.srv = HTTPServer(("127.0.0.1", 0), _FakeRagSearch)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)
        self.cfg = {"builtin": True, "remotes": [
            {"id": "lab", "url": f"http://127.0.0.1:{self.srv.server_port}",
             "collections": ["eu-normativa"]}]}
        for p in (patch.dict("server.whitelist.CONFIG", {"rag": self.cfg}),
                  patch.object(router, "_token", lambda rid: TOKEN if rid == "lab" else ""),
                  patch.object(model, "ready", lambda: True)):
            p.start()
            self.addCleanup(p.stop)
        patch.object(eu_corpus, "_refuse_tombstoned", lambda c: None).start()
        self.addCleanup(patch.stopall)

    def test_a_listed_collection_goes_to_its_remote_with_the_token(self):
        out = eu_corpus.search("contributo", collection="eu-normativa")
        self.assertEqual(out["results"][0]["name"], "remote-doc")
        path, auth = _FakeRagSearch.seen[-1]
        self.assertTrue(path.startswith("/search?"))
        self.assertNotIn(TOKEN, path)
        self.assertEqual(auth, f"Bearer {TOKEN}")

    def test_an_unlisted_collection_is_local(self):
        eu_corpus.ingest_text("mine", "d", "contributo massimo")
        self.assertEqual(eu_corpus.search("contributo", collection="mine")["results"][0]["name"], "d")
        self.assertEqual([p for p, _a in _FakeRagSearch.seen if p.startswith("/search")], [])

    def test_collections_merge_local_and_listed_remote_rows(self):
        eu_corpus.create_collection("mine", "SEAL-1")
        rows = {c["collection"]: c["backend"] for c in eu_corpus.collections()["collections"]}
        self.assertEqual(rows, {"mine": "local", "eu-normativa": "remote:lab"})

    def test_a_local_write_to_a_remote_name_is_409(self):
        with self.assertRaises(router.CollectionOnRemote) as cm:
            router.LOCAL.create_collection("eu-normativa", "SEAL-0")
        self.assertEqual(cm.exception.status, 409)

    def test_a_remote_down_is_the_502_error_and_names_no_token(self):
        self.srv.shutdown()
        self.srv.server_close()
        with self.assertRaisesRegex(RuntimeError, "irraggiungibile") as cm:
            eu_corpus.search("x", collection="eu-normativa")
        self.assertNotIn(TOKEN, str(cm.exception))
        out = eu_corpus.collections()
        self.assertEqual(out["unavailable"], ["lab"])

    def test_status_never_shows_the_token(self):
        st = router.status()
        self.assertEqual(st["remotes"][0]["token"], "present")
        self.assertTrue(st["remotes"][0]["ok"])
        self.assertNotIn(TOKEN, json.dumps(st))
        self.assertNotIn("ok", router.status(probe=False)["remotes"][0])
        self.assertNotIn(TOKEN, repr(router.remote_for("eu-normativa")))


class DisabledTests(RagHome):
    def test_builtin_off_or_model_absent_is_the_502_error(self):
        with patch.dict("server.whitelist.CONFIG", {"rag": {"builtin": False}}):
            with self.assertRaisesRegex(RuntimeError, "irraggiungibile.*non attivo"):
                eu_corpus.search("x", collection="c")
        with patch.dict("server.whitelist.CONFIG", {"rag": {"builtin": True}}), \
                patch.object(model, "ready", lambda: False):
            with self.assertRaisesRegex(RuntimeError, "irraggiungibile.*modello"):
                eu_corpus.list_documents("c")
            self.assertEqual(eu_corpus.collections(), {"collections": []})

    def test_bad_remote_entries_are_ignored(self):
        cfg = {"remotes": [{"id": "Bad Id", "url": "http://x"}, {"id": "ok", "url": "ftp://x"},
                           "junk", {"id": "good", "url": "https://r", "collections": ["a"]}]}
        with patch.dict("server.whitelist.CONFIG", {"rag": cfg}):
            self.assertEqual([r["id"] for r in router.remotes()], ["good"])
