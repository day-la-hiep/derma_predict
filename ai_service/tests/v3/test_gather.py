import unittest
from unittest.mock import MagicMock, patch

from app.context.agent_context import AgentContext
from app.graph.v3 import gather as gather_module


class PlanPatientCallsTest(unittest.TestCase):
    def test_question_only_searches_book_without_graph_match(self):
        with patch.object(gather_module, "search_book", MagicMock(return_value=None)) as search:
            calls = gather_module.plan_patient_calls(AgentContext(user_id="u", conversation_id=""), [], [], ["Viêm da cơ địa có lây không?"])
        self.assertEqual([(call["tool"], call["args"].get("query")) for call in calls], [("hybrid_search", "Viêm da cơ địa có lây không?")])
        search.assert_called_once_with("Viêm da cơ địa có lây không?", [])


if __name__ == "__main__":
    unittest.main()
