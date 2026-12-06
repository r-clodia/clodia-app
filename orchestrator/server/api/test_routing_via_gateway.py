"""#769 — the responder routing embeds through the gateway, never rag-search."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from . import gateway_internal, rag_store, responder_routing


class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


class EmbedViaGatewayTests(unittest.TestCase):
    def setUp(self):
        self.http = MagicMock()
        for p in (patch.object(gateway_internal, "http", lambda: self.http),
                  patch.object(rag_store, "_headers", lambda: {"Authorization": "Bearer svc"}),
                  patch.object(rag_store, "_rag_url",
                               lambda r="collections": f"http://gw/internal/rag/{r}")):
            p.start()
            self.addCleanup(p.stop)

    def test_embed_text_calls_embed_route_with_the_service_header(self):
        self.http.get.return_value = _Resp(200, {"vector": [0.1, 0.2], "dim": 2})
        self.assertEqual(responder_routing.embed_text("ciao", role="passage"), [0.1, 0.2])
        url = self.http.get.call_args.args[0]
        kw = self.http.get.call_args.kwargs
        self.assertEqual(url, "http://gw/internal/rag/embed_route")
        self.assertEqual(kw["params"], {"text": "ciao", "role": "passage"})
        self.assertEqual(kw["headers"], {"Authorization": "Bearer svc"})

    def test_a_503_from_the_gateway_is_none(self):
        self.http.get.return_value = _Resp(503, {"error": "modello non pronto"})
        self.assertIsNone(responder_routing.embed_text("ciao"))

    def test_the_gateway_unreachable_is_none(self):
        self.http.get.side_effect = OSError("down")
        self.assertIsNone(responder_routing.embed_text("ciao"))

    def test_titles_come_from_the_gateway_inventory(self):
        responder_routing._RAG_TITLES_CACHE.clear()
        with patch.object(rag_store, "list_documents",
                          return_value=[{"name": "AGA-guide"}, {"name": "HE_annex"}]):
            self.assertEqual(responder_routing._rag_title_list("eu-normativa"),
                             ["AGA guide", "HE annex"])

    def test_no_rag_search_host_is_left_in_the_orchestrator(self):
        root = Path(__file__).resolve().parents[1]
        hits = [str(p.relative_to(root)) for p in root.rglob("*.py")
                if not p.name.startswith("test_")
                and ("EU_RAG_SEARCH_URL" in p.read_text(encoding="utf-8")
                     or "rag-search:7900" in p.read_text(encoding="utf-8"))]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
