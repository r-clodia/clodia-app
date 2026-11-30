"""Per-method overrides of a room and the transitivity of an MCP's verbs
(clodia-platform#779): the composer chip of an intransitive MCP lists its
methods with allow / ask / disable, a transitive one lists its resources."""
from __future__ import annotations

import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from . import authz as A
from . import authz_runtime as R
from . import room_tools as RT
from .test_620_room_mcp import CAT, _Env

TOOLS_CAT = {
    **CAT,
    "web": {"id": "web", "label": "Web", "kind": "native", "namespaces": ["web"],
            "enumerable": True, "agent_verbs": True,
            "verbs": ["web.fetch", "web.search"], "write": [],
            "schemes": [{"scheme": "https", "direction": "source", "verbs": ["web.fetch"]}]},
    "calc": {"id": "calc", "label": "Calc", "kind": "mcp", "namespaces": ["calc"],
             "enumerable": True, "agent_verbs": True,
             "verbs": ["calc.add", "calc.mul"], "write": [], "schemes": []},
}


class TransitivityTests(unittest.TestCase):
    def test_scheme_mapped_verbs_are_transitive_the_others_not(self):
        with patch.object(R, "_component_named_verbs", lambda e: set()):
            self.assertEqual(RT.transitive_verbs(TOOLS_CAT["web"]), {"web.fetch"})
            self.assertEqual(RT.transitive_verbs(TOOLS_CAT["calc"]), set())

    def test_a_prefix_family_covers_its_members(self):
        e = {"verbs": ["github.create_issue", "github.create_pr", "github.list"],
             "schemes": [{"scheme": "https", "direction": "egress", "verbs": ["github.create_*"]}]}
        with patch.object(R, "_component_named_verbs", lambda e: set()):
            self.assertEqual(RT.transitive_verbs(e), {"github.create_issue", "github.create_pr"})

    def test_a_component_named_verb_is_transitive(self):
        with patch.object(R, "_component_named_verbs", lambda e: {"calc.mul"}):
            self.assertEqual(RT.transitive_verbs(TOOLS_CAT["calc"]), {"calc.mul"})

class CatalogueDetailTests(unittest.TestCase):
    def test_the_catalogue_carries_verbs_detail_and_scheme_detail(self):
        tools = [NS(name="calc.add", description="Somma  due numeri"), NS(name="calc.mul", description="")]
        reg = NS(connectors=[])
        with patch.object(RT, "_catalogue", lambda: {"calc": {"calc.add", "calc.mul"}}), \
                patch.object(RT, "_registry", lambda: reg), \
                patch("server.connectors.resolved.transport_backends", lambda: frozenset()), \
                patch.object(RT, "_is_write", lambda v: False), \
                patch.object(RT, "_tool_descriptions", lambda: {t.name: " ".join(t.description.split()) for t in tools}), \
                patch.object(R, "_component_named_verbs", lambda e: set()):
            e = RT.mcp_catalogue()["calc"]
        self.assertFalse(e["transitive"])
        self.assertEqual(e["verbs_detail"], [
            {"verb": "calc.add", "description": "Somma due numeri", "transitive": False},
            {"verb": "calc.mul", "description": "", "transitive": False}])

    def test_scheme_detail_comes_from_the_connector(self):
        form = NS(label="Cartella", example="gdrive:folder/ABC")
        sc = NS(name="gdrive", label="Cartella Drive", wildcard=False, forms=(form,))
        reg = NS(connectors=[NS(namespace="gdrive", schemes=(sc,))])
        d = RT._scheme_detail(reg, ["gdrive"], "gdrive")
        self.assertEqual(d, {"label": "Cartella Drive", "wildcard": False,
                             "forms": [{"label": "Cartella", "example": "gdrive:folder/ABC"}],
                             "placeholder": "gdrive:folder/ABC"})
        self.assertEqual(RT._scheme_detail(reg, ["web"], "https")["label"], "https")


class SetVerbTests(_Env):
    def setUp(self):
        super().setUp()
        p = patch.object(RT, "mcp_catalogue", lambda: TOOLS_CAT)
        p.start(); self.addCleanup(p.stop)

    def test_set_store_and_clear(self):
        RT.enable_mcp("SEAL-1", "blog", "calc")
        RT.set_verb("SEAL-1", "blog", "calc", "calc.mul", "deny")
        RT.set_verb("SEAL-1", "blog", "calc", "calc.add", "ask")
        self.assertEqual(self.meta()["tools"]["mcp"]["calc"]["verbs"],
                         {"calc.add": "ask", "calc.mul": "deny"})
        self.assertEqual(RT.verb_overrides(self.meta()), {"calc.add": "ask", "calc.mul": "deny"})
        RT.set_verb("SEAL-1", "blog", "calc", "calc.mul", "allow")
        RT.set_verb("SEAL-1", "blog", "calc", "calc.add", None)
        self.assertNotIn("verbs", self.meta()["tools"]["mcp"]["calc"])

    def test_refusals(self):
        with self.assertRaises(RT.ToolboxError):          # MCP not authorised
            RT.set_verb("SEAL-1", "blog", "calc", "calc.mul", "deny")
        RT.enable_mcp("SEAL-1", "blog", "calc")
        with self.assertRaises(RT.ToolboxError):          # not a verb of the MCP
            RT.set_verb("SEAL-1", "blog", "calc", "web.fetch", "deny")
        with self.assertRaises(RT.ToolboxError):          # bad effect
            RT.set_verb("SEAL-1", "blog", "calc", "calc.mul", "maybe")
        with self.assertRaises(RT.ToolboxError):          # unknown MCP
            RT.set_verb("SEAL-1", "blog", "nope", "x.y", "deny")

    def test_overrides_survive_a_resource_edit(self):
        RT.enable_mcp("SEAL-1", "blog", "web")
        RT.set_verb("SEAL-1", "blog", "web", "web.search", "deny")
        RT.set_resource("SEAL-1", "blog", "web", "https://example.org", "allow")
        self.assertEqual(RT.verb_overrides(self.meta()), {"web.search": "deny"})

    def test_a_stored_allow_or_garbage_is_ignored(self):
        RT.enable_mcp("SEAL-1", "blog", "calc")
        m = self.meta()
        m["tools"]["mcp"]["calc"]["verbs"] = {"calc.add": "allow", "calc.mul": "BOGUS", "": "deny"}
        self.assertEqual(RT.verb_overrides(m), {})


class VerbTupleTests(_Env):
    def setUp(self):
        super().setUp()
        p = patch.object(RT, "mcp_catalogue", lambda: TOOLS_CAT)
        p.start(); self.addCleanup(p.stop)

    def _tuples(self):
        R.invalidate()
        return R.tuples_for("clodia", "SEAL-1/blog")

    def test_deny_hides_the_method_and_leaves_the_others(self):
        RT.enable_mcp("SEAL-1", "blog", "calc")
        RT.set_verb("SEAL-1", "blog", "calc", "calc.mul", "deny")
        g, t = self._tuples()
        self.assertFalse(A.available(g, t, agent="clodia", verb="calc.mul"))
        self.assertTrue(A.available(g, t, agent="clodia", verb="calc.add"))

    def test_ask_turns_every_call_into_a_gate(self):
        RT.enable_mcp("SEAL-1", "blog", "calc")
        RT.set_verb("SEAL-1", "blog", "calc", "calc.add", "ask")
        g, t = self._tuples()
        self.assertTrue(A.available(g, t, agent="clodia", verb="calc.add"))
        d = A.decide(g, t, agent="clodia", verb="calc.add", resource="*", targets=[None], kind=A.READ)
        self.assertEqual(d.effect, "ask")

    def test_an_override_beats_the_resource_rows_of_its_verb(self):
        RT.enable_mcp("SEAL-1", "blog", "web")
        RT.set_resource("SEAL-1", "blog", "web", "https://example.org", "allow")
        RT.set_verb("SEAL-1", "blog", "web", "web.fetch", "deny")
        g, t = self._tuples()
        self.assertFalse(A.available(g, t, agent="clodia", verb="web.fetch"))
