import asyncio
from collections.abc import Callable
from typing import Any

from app.infra.embedding_client import EmbeddingClient

BATCH = 64
CONCURRENCY = 4  # số lô gọi embedding cùng lúc; 429 đã có backoff trong EmbeddingClient


async def embed_chunks(chunks: list[dict[str, Any]], embedding: EmbeddingClient,
                       on_progress: Callable[[int, int, str], None]) -> tuple[list[list[float]], int, str]:
    """Vector cho từng chunk (theo `context_text`) -> (vectors, số chiều, tên model)."""
    gate, done = asyncio.Semaphore(CONCURRENCY), [0]

    async def embed_batch(part: list[dict[str, Any]]) -> list[list[float]]:
        async with gate:
            vecs = await embedding.aembed([c["context_text"] for c in part])
        done[0] += len(part)
        on_progress(done[0], len(chunks), "tạo vector cho đoạn nội dung")  # ném StageCancelled khi bấm Dừng
        return vecs

    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(embed_batch(chunks[i : i + BATCH])) for i in range(0, len(chunks), BATCH)]
    except ExceptionGroup as eg:
        raise eg.exceptions[0] from None  # service bắt StageCancelled/StageError, không bắt ExceptionGroup
    # đọc theo thứ tự tạo task nên vector khớp thứ tự chunk
    return [v for t in tasks for v in t.result()], embedding.dim, embedding.model
