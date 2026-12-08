import asyncio
import unittest
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app import turn
from app.context.turn_context_builder import build_context
from app.dto.turn_request import TurnAttachment, TurnRequest
from app.controller import internal_controller as turn_runner
from app.main import app as main_app
from app.config.settings import settings

HEADERS = {"X-Internal-Key": settings.INTERNAL_API_KEY}


def make_request(**overrides: Any) -> TurnRequest:
    data: dict[str, Any] = {"type": "turn", "conversation_id": "c1", "message_id": "m1", "content": "tôi bị ngứa"}
    data.update(overrides)
    return TurnRequest.model_validate(data)


class FakeRedis:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    async def add_stream_event(self, stream: str, event: str, **_: Any) -> str:
        self.events.append((stream, event))
        return "1-0"


class FinishTurnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.redis, self.conversation = FakeRedis(), AsyncMock()
        for target, value in (("get_redis_client", self.redis), ("get_conversation_client", self.conversation)):
            patcher = patch.object(turn, target, lambda v=value: v)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("app.middleware.tool_step_events.get_redis_client", lambda: self.redis)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reply_is_saved_before_done_event(self) -> None:
        async def check_before_done(*_: Any) -> None:
            self.assertEqual(self.redis.events, [])

        self.conversation.post_turn_result.side_effect = check_before_done
        asyncio.run(turn.finish_turn(make_request(), {"type": "message.done", "content": "ok"}, content="ok"))
        self.assertEqual([e[0] for e in self.redis.events], ["conversation:events:c1"] * 2)
        self.assertEqual(self.redis.events[1][1], "[DONE]")
        message_id, body = self.conversation.post_turn_result.await_args.args
        self.assertEqual((message_id, body["status"], body["content"]), ("m1", "done", "ok"))

    def test_callback_failure_still_finishes_stream(self) -> None:
        self.conversation.post_turn_result.side_effect = RuntimeError("conversation offline")
        with self.assertLogs("app.turn", level="ERROR"):
            asyncio.run(turn.finish_turn(make_request(), {"type": "message.done", "content": "ok"}, content="ok"))
        self.assertEqual(len(self.redis.events), 2)
        self.assertEqual(self.redis.events[-1][1], "[DONE]")


class BuildContextTest(unittest.TestCase):
    def test_pulls_conversation_by_id(self) -> None:
        conversation = AsyncMock()
        conversation.get_conversation.return_value = {"user_id": "u1", "patient_profile_id": "pp-1", "model": "gemma4-26b"}
        req = make_request(attached_files=[TurnAttachment(file_name="a.jpg", content_type="image/jpeg", storage_key="k/a.jpg")])
        # Tự đặt bảng ánh xạ để test không phụ thuộc .env
        with patch("app.context.turn_context_builder.get_conversation_client", lambda: conversation), \
                patch.object(settings, "AGENT_MODEL_CHOICES", {"gemma4-26b": "openrouter:google/gemma-4-26b-a4b-it"}):
            context = asyncio.run(build_context(req))
        self.assertEqual(context.image_keys, ["k/a.jpg"])
        self.assertEqual(context.model, "openrouter:google/gemma-4-26b-a4b-it")

    def test_missing_conversation_degrades_to_empty_context(self) -> None:
        conversation = AsyncMock()
        conversation.get_conversation.return_value = None
        with patch("app.context.turn_context_builder.get_conversation_client", lambda: conversation):
            context = asyncio.run(build_context(make_request()))
        self.assertEqual(context.model, "")


class TurnRunnerAndApiTest(unittest.TestCase):
    def test_cancel_stops_running_turn(self) -> None:
        async def scenario() -> tuple[list[str], bool, bool]:
            calls: list[str] = []
            started = asyncio.Event()

            async def slow_turn(req: TurnRequest) -> None:
                calls.append("turn")
                started.set()
                await asyncio.sleep(30)

            with patch.object(turn_runner, "handle_turn", slow_turn):
                task = asyncio.create_task(turn_runner.run_turn(make_request(message_id="m1")))
                await started.wait()
                cancelled = turn_runner.cancel_turn("m1")
                await asyncio.sleep(0)
                with self.assertRaises(asyncio.CancelledError):
                    await task
                return calls, cancelled, turn_runner.cancel_turn("m1")

        calls, cancelled, again = asyncio.run(scenario())
        self.assertEqual(calls, ["turn"])
        self.assertEqual((cancelled, again), (True, False))

    def test_api_requires_internal_key_and_accepts_turn(self) -> None:
        client = TestClient(main_app)  # không vào `with`: không chạy lifespan (Postgres)
        body = make_request().model_dump()
        self.assertEqual(client.post("/internal/turns", json=body).status_code, 403)
        with patch("app.controller.internal_controller.start_turn") as start:
            r = client.post("/internal/turns", json=body, headers=HEADERS)
        self.assertEqual((r.status_code, r.json()), (202, {"accepted": True}))
        self.assertEqual(start.call_args.args[0].message_id, "m1")
        with patch("app.controller.internal_controller.cancel_turn", return_value=True):
            self.assertEqual(client.post("/internal/turns/m1/cancel", headers=HEADERS).json(), {"cancelled": True})


if __name__ == "__main__":
    unittest.main()
