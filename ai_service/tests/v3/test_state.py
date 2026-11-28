import unittest

from app.state.v3.facts import Fact, merge_facts


def make(text: str, source: str = "text", graph_id: str | None = "HP:1", **kw: object) -> Fact:
    return Fact.model_validate({"slot": "symptom", "text": text, "graph_id": graph_id, "source": source, **kw})


class FactTest(unittest.TestCase):
    def test_json_round_trip(self):
        fact = make("ngứa", assertion="absent", source_ref="m1")
        self.assertEqual(Fact.model_validate(fact.model_dump(mode="json")), fact)

    def test_text_replaces_same_key_image_does_not(self):
        known = [make("ngứa", source="image")]
        self.assertEqual(merge_facts(known, [make("ngứa nhiều")])[0].source, "text")
        known = [make("ngứa")]
        self.assertEqual(merge_facts(known, [make("ngứa?", source="image")])[0].text, "ngứa")

    def test_unlinked_facts_keyed_by_text(self):
        merged = merge_facts([make("Ngứa ", graph_id=None)], [make("ngứa", graph_id=None), make("đau", graph_id=None)])
        self.assertEqual(len(merged), 2)


if __name__ == "__main__":
    unittest.main()
