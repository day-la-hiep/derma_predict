import asyncio
from collections.abc import Callable
from typing import Any

from app.infra.embedding_client import EmbeddingClient

BATCH = 64
CONCURRENCY = 4  # số lô gọi embedding cùng lúc; 429 đã có backoff trong EmbeddingClient


async def embed_chunks(chunks: list[dict[str, Any]], embedding: EmbeddingClient,
                       on_progress: Callable[[int, int, str], None]) -> tuple[list[list[float]], int, str]:
    """Vector cho từng chunk (theo `context_text`) -> (vectors, số chiều, tên model)."""
    gate = asyncio.Semaphore(CONCURRENCY)
    embedded_count = 0

    async def embed_batch(batch: list[dict[str, Any]]) -> list[list[float]]:
        nonlocal embedded_count
        async with gate:
            vectors = await embedding.aembed([chunk["context_text"] for chunk in batch])
        embedded_count += len(batch)
        on_progress(embedded_count, len(chunks), "tạo vector cho đoạn nội dung")  # ném StageCancelled khi bấm Dừng
        return vectors

    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(embed_batch(chunks[start : start + BATCH])) for start in range(0, len(chunks), BATCH)]
    except ExceptionGroup as eg:
        raise eg.exceptions[0] from None  # service bắt StageCancelled/StageError, không bắt ExceptionGroup
    # đọc theo thứ tự tạo task nên vector khớp thứ tự chunk
    vectors: list[list[float]] = []
    for task in tasks:
        vectors.extend(task.result())
    return vectors, embedding.dim, embedding.model
