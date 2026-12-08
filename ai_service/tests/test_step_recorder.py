import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from langchain_core.messages import AIMessage, HumanMessage

from app.common.tracing import build_run_config
from app.config.settings import settings
from app.context.agent_context import AgentContext
from app.flows import chat as chat_graph
from app.state.chat_state import ChatState


async def answer(state: ChatState, runtime: Any) -> dict[str, Any]:
    return {"messages": [AIMessage(content="ok")]}


def run_turn(conversation_id: str) -> None:
    with patch.object(chat_graph, "answer_question", answer):
        graph = chat_graph.build_chat_graph()
    ctx = AgentContext(conversation_id=conversation_id)
    asyncio.run(graph.ainvoke({"messages": [HumanMessage(content="a")]}, config=build_run_config(conversation_id), context=ctx))


class StepRecorderTest(unittest.TestCase):
    def test_writes_one_line_per_node_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(settings, "AGENT_STEP_LOG_DIR", tmp):
                run_turn("conv-1")
            lines = [json.loads(x) for x in (Path(tmp) / "conv-1.jsonl").read_text(encoding="utf-8").splitlines()]
        nodes = [r["node"] for r in lines]
        self.assertEqual(nodes, ["qa"])
        self.assertIn("messages", lines[0]["output_keys"])
        self.assertIsNone(lines[0]["error"])

    def test_disabled_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(settings, "AGENT_STEP_LOG_DIR", ""):
                run_turn("conv-2")
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
