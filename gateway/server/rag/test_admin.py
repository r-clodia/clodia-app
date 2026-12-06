"""#769 — the RAG settings: built-in on/off, remotes with a vault token that
no answer ever carries."""
from __future__ import annotations

import json
from unittest.mock import patch

from . import admin, model, router
from .testkit import RagHome


class AdminTests(RagHome):
    def setUp(self):
        super().setUp()
        self.cfg: dict = {}
        self.vault: dict = {}
        for p in (patch.dict("server.whitelist.CONFIG", self.cfg, clear=False),
                  patch.object(admin, "_save", lambda: None),
                  patch("server.vault.deposit",
                        lambda c, b, **k: self.vault.__setitem__(c, b)),
                  patch("server.vault.remove", lambda c: self.vault.pop(c, None) is not None),
                  patch.object(router, "_token",
                               lambda rid: (self.vault.get(f"rag_remote_{rid}") or {}).get("token", ""))):
            p.start()
            self.addCleanup(p.stop)
        from server import whitelist
        whitelist.CONFIG.pop("rag", None)

    def test_enable_starts_the_download(self):
        with patch.object(model, "start_download", return_value=True) as dl:
            st = admin.enable()
        dl.assert_called_once()
        self.assertTrue(st["builtin"])
        self.assertFalse(admin.disable()["builtin"])

    def test_a_remote_with_a_token_never_shows_it(self):
        st = admin.set_remote({"id": "lab", "url": "https://rag.example/",
                               "collections": ["b", "a"], "token": "tok-123"})
        self.assertEqual(self.vault["rag_remote_lab"], {"token": "tok-123"})
        self.assertEqual(st["remotes"][0]["collections"], ["a", "b"])
        self.assertEqual(st["remotes"][0]["url"], "https://rag.example")
        self.assertEqual(st["remotes"][0]["token"], "present")
        self.assertNotIn("tok-123", json.dumps(st))
        # Without `token` the stored one stays; with "" it goes.
        admin.set_remote({"id": "lab", "url": "https://rag.example", "collections": ["a"]})
        self.assertIn("rag_remote_lab", self.vault)
        admin.set_remote({"id": "lab", "url": "https://rag.example", "collections": ["a"],
                          "token": ""})
        self.assertNotIn("rag_remote_lab", self.vault)

    def test_bad_remotes_are_refused(self):
        for body in ({"id": "Bad", "url": "https://x"}, {"id": "ok", "url": "ftp://x"},
                     {"id": "ok", "url": "https://x", "collections": "a"}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                admin.set_remote(body)
        admin.set_remote({"id": "one", "url": "https://x", "collections": ["a"]})
        with self.assertRaisesRegex(ValueError, "già servite"):
            admin.set_remote({"id": "two", "url": "https://y", "collections": ["a"]})

    def test_remove_drops_the_entry_and_the_token(self):
        admin.set_remote({"id": "lab", "url": "https://x", "collections": ["a"], "token": "t"})
        self.assertEqual(admin.remove_remote("lab")["remotes"], [])
        self.assertNotIn("rag_remote_lab", self.vault)
        with self.assertRaises(LookupError):
            admin.remove_remote("lab")
