import asyncio
import unittest
from unittest.mock import patch

from app.config.settings import settings
from app.infra.embedding_client import EmbeddingClient


class EmbeddingGatherTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = patch.multiple(settings, OPENROUTER_API_KEY="test")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = EmbeddingClient()
        self.posts: list[list[str]] = []

        async def fake_post(batch: list[str]) -> list[list[float]]:
            self.posts.append(batch)
            # vector đánh dấu bằng độ dài chuỗi để kiểm câu nào nhận vector nào
            return [[float(len(text))] * settings.EMBEDDING_DIM for text in batch]

        self.client.post_batch_async = fake_post  # type: ignore[method-assign]

    def test_concurrent_queries_share_one_request(self) -> None:
        async def go() -> list[list[float]]:
            return await asyncio.gather(*(self.client.aembed_query("q" * n) for n in range(1, 6)))

        vectors = asyncio.run(go())
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(len(self.posts[0]), 5)
        # mỗi câu nhận đúng vector của mình (độ dài khác nhau → giá trị khác nhau)
        self.assertEqual(len({v[0] for v in vectors}), 5)

    def test_duplicate_queries_sent_once(self) -> None:
        async def go() -> list[list[float]]:
            return await asyncio.gather(*(self.client.aembed_query("ngứa") for _ in range(4)))

        vectors = asyncio.run(go())
        self.assertEqual([len(p) for p in self.posts], [1])
        self.assertEqual(len(vectors), 4)

    def test_more_than_batch_splits_requests(self) -> None:
        async def go() -> None:
            await asyncio.gather(*(self.client.aembed_query(f"q{i}") for i in range(40)))

        asyncio.run(go())
        # 40 câu → 5 request 8 câu
        self.assertEqual([len(p) for p in self.posts], [8] * 5)

    def test_error_reaches_every_waiting_query(self) -> None:
        async def broken(batch: list[str]) -> list[list[float]]:
            raise RuntimeError("openrouter down")

        self.client.post_batch_async = broken  # type: ignore[method-assign]

        async def go() -> list[object]:
            return await asyncio.gather(*(self.client.aembed_query(f"q{i}") for i in range(3)), return_exceptions=True)

        results = asyncio.run(go())
        self.assertTrue(all(isinstance(r, RuntimeError) for r in results))


if __name__ == "__main__":
    unittest.main()
