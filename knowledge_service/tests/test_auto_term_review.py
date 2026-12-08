import unittest

from app.pipeline.standard_graph.schema import Vocabulary
from app.services.document_graph_service import automatic_term_choices

EMPTY = Vocabulary(version="t", terms=[])


class AutomaticTermChoicesTests(unittest.TestCase):
    def setUp(self):
        self.row = {"key": "methotrexate", "kind": "Drug", "action": "new", "error": "", "code": "", "target": "",
                    "name_vi": "Methotrexat", "name_en": "Methotrexate", "aspect": "", "organ": "", "compose": [], "candidates": []}

    def test_every_valid_suggestion_is_applied_for_every_kind(self):
        for change in ({}, {"kind": "Lesion"}, {"kind": "BodySite"}, {"action": "synonym", "target": "Drug:x"}, {"action": "reject"}):
            [choice] = automatic_term_choices([{**self.row, **change}], EMPTY)
            self.assertEqual(choice["action"], change.get("action", "new"))
            self.assertEqual(choice["compose"], [])

    def test_invalid_and_insufficient_suggestions_wait(self):
        for change in ({"error": "x"}, {"action": "insufficient"}):
            self.assertEqual(automatic_term_choices([{**self.row, **change}], EMPTY), [])

    def test_unknown_code_is_dropped_instead_of_failing(self):
        [choice] = automatic_term_choices([{**self.row, "code": "SNOMED_VN:khong-co"}], EMPTY)
        self.assertEqual(choice["code"], "")

    def test_code_owned_by_another_value_is_dropped(self):
        values = Vocabulary.model_validate({"version": "t", "terms": [
            {"id": "SystemicFinding:concave_nasal_ridge", "kind": "SystemicFinding", "name_vi": "sống mũi lõm", "name_en": "Concave nasal ridge",
             "source": "t", "standard_ids": ["HP:0011120"]}]})
        row = {**self.row, "kind": "Lesion", "key": "song-mui-lom", "name_vi": "sống mũi lõm", "code": "HP:0011120"}
        first, second = automatic_term_choices([row, {**row, "key": "khac"}], values)
        self.assertEqual((first["code"], second["code"]), ("", ""))
        [own] = automatic_term_choices([{**row, "action": "synonym", "target": "SystemicFinding:concave_nasal_ridge"}], values)
        self.assertEqual(own["code"], "HP:0011120")


if __name__ == "__main__":
    unittest.main()
