import unittest

from app.services.graph_search_service import find_node_ids, rank_chunk_ids

ROWS = [
    {"id": "disease:psoriasis", "names": ["vảy nến", None]},
    {"id": "BodySite:mong", "names": ["mông"]},
    {"id": "BodySite:mong_tay", "names": ["móng"]},
    {"id": "Symptom:ngua", "names": ["ngứa"]},
]


class GraphSearchTest(unittest.TestCase):
    def test_matches_exact_accents_before_folding(self):
        self.assertEqual(find_node_ids(["mông"], ROWS), {"BodySite:mong": "mông"})
        self.assertEqual(set(find_node_ids(["vay nen"], ROWS)), {"disease:psoriasis"})
        self.assertEqual(find_node_ids(["không có"], ROWS), {})

    def test_chunk_touching_more_terms_ranks_first(self):
        matched = {"disease:psoriasis": "vảy nến", "Symptom:ngua": "ngứa"}
        rows = [
            {"id": "disease:psoriasis", "chunk_ids": ["a", "b", "b"]},
            {"id": "Symptom:ngua", "chunk_ids": ["c", "a"]},
        ]
        self.assertEqual(rank_chunk_ids(rows, matched, 10), ["a", "b", "c"])
        self.assertEqual(rank_chunk_ids(rows, matched, 1), ["a"])


if __name__ == "__main__":
    unittest.main()
