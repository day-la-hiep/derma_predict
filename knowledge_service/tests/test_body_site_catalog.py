import unittest
from pathlib import Path

from app.pipeline.standard_graph.schema import Vocabulary


class BodySiteCatalogTest(unittest.TestCase):
    def setUp(self):
        seed = Path(__file__).resolve().parents[1] / "graph_seed/body-site-baseline.json"
        self.catalog = Vocabulary.model_validate_json(seed.read_bytes())

    def test_tree_is_closed_and_acyclic(self):
        ids = {t.id for t in self.catalog.terms}
        parent = {t.id: t.parent for t in self.catalog.terms}
        for term in self.catalog.terms:
            self.assertEqual(term.kind, "BodySite")
            self.assertTrue(term.parent is None or term.parent in ids, term.id)
            seen: set[str] = set()
            node: str | None = term.id
            while node:
                self.assertNotIn(node, seen, term.id)
                seen.add(node)
                node = parent[node]
        names = [t.name_vi for t in self.catalog.terms]
        self.assertEqual(len(names), len(set(names)))
