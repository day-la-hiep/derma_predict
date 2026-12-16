import asyncio
import unittest
from typing import Any
from unittest.mock import patch

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from app.common.tracing import build_run_config
from app.context.agent_context import AgentContext
from app.flows import chat as chat_graph
from app.prompt.chat_prompt import DISCLAIMER


class FakeModel:
    def __init__(self, answer: str, rewrite: str = "") -> None:
        self.answer, self.rewrite = answer, rewrite
        self.prompts: list[Any] = []

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return AIMessage(content=self.rewrite)

    async def astream(self, messages: list[Any]):
        self.prompts.append(messages)
        for part in self.answer.split(" "):
            yield AIMessageChunk(content=part + " ")


def make_hybrid() -> list[dict[str, Any]]:
    chunk = {"title": "Da liễu học", "section": "Vảy nến", "pages": "tr.12", "text": "Vảy nến không lây."}
    return [chunk]


class QaGraphTest(unittest.TestCase):
    def run_graph(self, model: FakeModel, messages: list[Any], audience: str = "") -> tuple[str, list[str]]:
        queries: list[str] = []

        async def fake_hybrid(query: str) -> list[dict[str, Any]]:
            queries.append(query)
            return make_hybrid()

        graph = chat_graph.build_chat_graph()
        ctx = AgentContext(conversation_id="", audience=audience)
        with patch.object(chat_graph, "get_model", lambda *_: model), patch.object(chat_graph, "run_hybrid", fake_hybrid):
            state = asyncio.run(graph.ainvoke({"messages": messages}, config=build_run_config("c-qa"), context=ctx))
        return state["messages"][-1].text, queries

    def test_patient_answer_has_no_cites_or_sources(self) -> None:
        model = FakeModel("Vảy nến không lây [E1], [E2].")
        content, _ = self.run_graph(model, [HumanMessage(content="Vảy nến có lây không?")])
        self.assertIn("Vảy nến không lây.", content)
        self.assertNotIn("E1", content)
        self.assertNotIn("Nguồn", content)
        self.assertTrue(content.endswith(DISCLAIMER))

    def test_doctor_answer_keeps_known_cites_and_adds_sources_and_disclaimer(self) -> None:
        model = FakeModel("Vảy nến không lây [E1] [E9].")
        content, queries = self.run_graph(model, [HumanMessage(content="Vảy nến có lây không?")], audience="doctor")
        self.assertEqual(queries, ["Vảy nến có lây không?"])
        self.assertIn("[E1]", content)
        self.assertNotIn("E9", content)
        self.assertIn("- [E1] Da liễu học tr.12", content)
        self.assertTrue(content.endswith(DISCLAIMER))

    def test_follow_up_question_is_rewritten_before_search(self) -> None:
        model = FakeModel("Không lây [E1].", rewrite="Vảy nến có lây không")
        history = [HumanMessage(content="Vảy nến là gì?"), AIMessage(content="Vảy nến là bệnh mạn tính."), HumanMessage(content="Bệnh đó có lây không?")]
        _, queries = self.run_graph(model, history)
        self.assertEqual(queries, ["Vảy nến có lây không"])

    def test_small_talk_skips_search_sources_and_disclaimer(self) -> None:
        model = FakeModel("Chào bạn!", rewrite="KHONG_TRA_CUU")
        content, queries = self.run_graph(model, [HumanMessage(content="xin chào")])
        self.assertEqual(queries, [])
        self.assertEqual(content, "Chào bạn!")


if __name__ == "__main__":
    unittest.main()
