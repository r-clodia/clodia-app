"""#787 (owner, 2 Dec 2026): an agent that names a datastore the room does
not import is told the exact names it does import. Clodia had guessed
`assetti-contabili:tomato` for `assetti-contabili/contabilita:tomato` and took
the refusal for a missing permission."""
from __future__ import annotations

from . import topic_data as td
from .test_590_topic_data import _Base


class ImportedNamesTests(_Base):
    def test_a_wrong_name_lists_the_imported_ones(self):
        self.imp()
        with self.assertRaises(PermissionError) as cm:
            self.auth("clodia", res="tomato-pack/clienti-sbagliato")
        msg = str(cm.exception)
        self.assertIn("non è importato", msg)
        self.assertIn("usa il nome esatto", msg)
        self.assertIn("tomato-pack/clienti", msg)

    def test_a_room_with_no_datastore_says_so(self):
        with self.assertRaises(PermissionError) as cm:
            self.auth("clodia", scope="SEAL-1/blog", clearance="SEAL-1")
        self.assertIn("non importa nessun datastore", str(cm.exception))

    def test_the_hint_lists_only_that_kind(self):
        meta = {"data": [{"kind": "datastore", "name": "b/x"}, {"kind": "rag", "name": "eu"},
                         {"kind": "datastore", "name": "a/y"}]}
        self.assertEqual(td.imported_names_hint(meta, "datastore"),
                         "; importati qui (usa il nome esatto): a/y, b/x")
