import unittest

from app.services.document_graph_service import automatic_term_choices


class AutomaticTermChoicesTests(unittest.TestCase):
    def setUp(self):
        self.row = {"key": "nốt sần", "kind": "Lesion", "action": "synonym", "error": "", "target": "Lesion:papule", "compose": []}

    def test_every_valid_suggestion_is_applied(self):
        for action in ("synonym", "compose", "reject"):
            [choice] = automatic_term_choices([{**self.row, "action": action}])
            self.assertEqual(choice["action"], action)

    def test_invalid_and_insufficient_suggestions_wait(self):
        for change in ({"error": "x"}, {"action": "insufficient"}):
            self.assertEqual(automatic_term_choices([{**self.row, **change}]), [])


if __name__ == "__main__":
    unittest.main()
