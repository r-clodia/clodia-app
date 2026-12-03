"""clodia-platform#791 (owner, 3 Dec 2026): the mailbox service and the topic
mailbox, no Email capability.

- A connected mailbox (`mailbox:<account>`) is read by the courier for the
  room's subscribed contacts, and is receive-only until its send opt-in.
- The topic mailbox (the room's own address) receives from anyone, always.
- The subscribed contacts are ONE list per room, both directions:
  `mailfrom:` and `mailto:` entries together.
- No global mailbox delivers to rooms; no Email capability exists.
- Once at boot: `email` leaves every room, every mailbox goes receive-only,
  legacy `outbox:` entries go.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from . import courier_send, egress, mail_courier_api as C, room_mailboxes as RM
from . import room_tools as RT, whitelist
from .test_734_room_mailboxes import _Rooms


class SendOptIn(_Rooms):
    def test_a_connected_mailbox_receives_and_does_not_send(self):
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio")
        self.assertEqual(RM.connected_accounts(self.meta()), ["studio"])
        self.assertFalse(RM.send_enabled(self.meta(), "studio"))
        self.assertEqual(RM.outbox_account("SEAL-1", "blog"), [])

    def test_the_opt_in_is_stored_and_switched_off(self):
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio")
        RT.set_mailbox_send("SEAL-1", "blog", "mailbox:studio", True)
        self.assertEqual(self.meta()["tools"]["mcp"]["mailbox:studio"].get("send"), True)
        self.assertEqual(RM.outbox_account("SEAL-1", "blog"), ["studio"])
        RT.set_mailbox_send("SEAL-1", "blog", "mailbox:studio", False)
        self.assertNotIn("send", self.meta()["tools"]["mcp"]["mailbox:studio"])
        self.assertEqual(RM.outbox_account("SEAL-1", "blog"), [])

    def test_only_a_connected_mailbox_takes_the_opt_in(self):
        with self.assertRaises(RT.ToolboxError):
            RT.set_mailbox_send("SEAL-1", "blog", "mailbox:studio", True)
        with self.assertRaises(RT.ToolboxError):
            RT.set_mailbox_send("SEAL-1", "blog", "github", True)

    def test_revoking_the_mailbox_drops_the_opt_in(self):
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio")
        RT.set_mailbox_send("SEAL-1", "blog", "mailbox:studio", True)
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio", False)
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio")
        self.assertFalse(RM.send_enabled(self.meta(), "studio"))


class NoEmailCapability(unittest.TestCase):
    def test_email_is_not_offered_even_with_the_mail_connector(self):
        groups = {"email": {"connectors": {"mail"}, "namespaces": {"email"}, "label": "Email"}}
        with patch.object(RT, "_catalogue", lambda: {}), \
                patch.object(RT, "_groups", lambda: groups), \
                patch.object(RT, "_mailbox_entries", lambda: {"mailbox:studio": {
                    "id": "mailbox:studio", "agent_verbs": False}}), \
                patch.object(RT, "_registry", lambda: {}):
            cat = RT.mcp_catalogue()
        self.assertNotIn("email", cat)
        self.assertIn("mailbox:studio", cat)


class CourierRows(_Rooms):
    def test_rows_only_from_connected_mailboxes_and_the_room_address(self):
        """No global mailbox, no legacy `inbox:` entry, no Email check."""
        whitelist.CONFIG["source_allow"] = ["inbox:info@x.it"]          # a global mailbox
        whitelist.CONFIG.setdefault("scope_source_allow", {})["SEAL-1/other"] = [
            "mailfrom:a@b.it", "inbox:studio@x.it"]                       # legacy entry
        RT.enable_mcp("SEAL-1", "blog", "mailbox:studio")
        with patch.object(C, "_colony_rooms", lambda existing, indexed=False: []), \
                patch.object(C, "_topic_exists", lambda t, n: True):
            out = C.rooms()
        self.assertEqual([(r["tier"], r["name"], r["account"]) for r in out],
                         [("SEAL-1", "blog", "studio")])

    def test_the_room_address_row_stays(self):
        tagged = [{"tier": "SEAL-1", "name": "other", "account": "devnullboxx",
                   "address": "box@gmail.com", "tag": "AB12C", "senders": 0}]
        with patch.object(C, "_colony_rooms", lambda existing, indexed=False: list(tagged)):
            out = C.rooms()
        self.assertEqual([r.get("tag") for r in out], ["AB12C"])


class Contacts(_Rooms):
    def _scope(self, ingress=(), egress_=()):
        whitelist.CONFIG.setdefault("scope_source_allow", {})["SEAL-1/blog"] = list(ingress)
        whitelist.CONFIG.setdefault("scope_egress_allow", {})["SEAL-1/blog"] = list(egress_)

    def test_a_recipient_is_a_sender_too(self):
        self._scope(ingress=["mailfrom:*@acme.it"], egress_=["mailto:mario@x.it"])
        rules = [r.lower() for r in egress.room_sender_rules("SEAL-1/blog")]
        self.assertIn("mailfrom:*@acme.it", rules)
        self.assertIn("mailfrom:mario@x.it", rules)

    def test_a_sender_address_may_be_written_to_a_domain_asks(self):
        self._scope(ingress=["mailfrom:luigi@y.it", "mailfrom:*@acme.it"])
        self.assertTrue(courier_send.allowed("luigi@y.it", "SEAL-1/blog"))
        self.assertFalse(courier_send.allowed("chiunque@acme.it", "SEAL-1/blog"))
        self.assertFalse(courier_send.allowed("altro@z.it", "SEAL-1/blog"))


class Migration(_Rooms):
    def test_once_email_goes_mailboxes_go_receive_only_outbox_goes(self):
        meta, ver = self.svc._read_meta("SEAL-1", "blog")
        meta["tools"] = {"enabled": [], "mcp": {
            "email": {"resources": []},
            "mailbox:studio": {"resources": [], "send": True},
            "github": {"resources": []}}}
        self.svc._write_meta("SEAL-1", "blog", meta, base_version=ver)
        whitelist.CONFIG.setdefault("scope_egress_allow", {})["SEAL-1/blog"] = [
            "mailto:mario@x.it", "outbox:studio@x.it"]
        with patch.object(RT, "email_mcp_ids", lambda: frozenset({"email"})), \
                patch.object(whitelist, "save_config", lambda: None):
            plan = RM.migrate_service(dry_run=True)
            self.assertEqual(plan["plan"]["email_removed"], ["SEAL-1/blog"])
            self.assertIn("email", self.meta()["tools"]["mcp"])          # dry run writes nothing
            out = RM.migrate_service()
            again = RM.migrate_service()
        self.assertTrue(out["done"])
        self.assertEqual(out["send_off"], {"SEAL-1/blog": ["studio"]})
        self.assertEqual(out["outbox_removed"], {"SEAL-1/blog": 1})
        mcp = self.meta()["tools"]["mcp"]
        self.assertEqual(sorted(mcp), ["github", "mailbox:studio"])
        self.assertNotIn("send", mcp["mailbox:studio"])
        self.assertEqual(egress.scope_uris("egress", "SEAL-1/blog"), ["mailto:mario@x.it"])
        self.assertFalse(again["done"])                                   # once
