"""Embedding dùng chung (OpenRouter)"""
import asyncio
import time

import httpx

from app.config.settings import settings
from app.infra.text_clean import clean_text

_BATCH = 32
# Gom câu tra đến gần như cùng lúc vào một request: một lượt chat bắn vài chục câu tra song song,
# gọi riêng từng câu thì xếp hàng ở thread pool + OpenRouter (đo 2026-11-21: p50 1,5 s nhưng p95 34 s)
_GATHER_WINDOW = 0.02
# Câu tra gộp thành request 8 câu gửi song song: đo 40 câu đồng thời (2026-11-21, median 4 lần) cũ 45 s, lô 8 = 8,6 s,
# lô 16 / 32 ≈ 17 s (một request lớn chậm là cả đợt chờ)
_GATHER_MAX = 8
# Qwen3-Embedding được huấn luyện với query dạng "Instruct: ...\nQuery: ..." (đoạn văn thì để nguyên)
_QUERY_INSTRUCTION = "Given a Vietnamese or English dermatology question, retrieve relevant textbook passages that answer it"
_TERM_INSTRUCTION = "Given a Vietnamese or English description of a skin sign, symptom or disease, retrieve the medical term with the same meaning"


class EmbeddingClient:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._queue: list[tuple[str, asyncio.Future[list[float]]]] = []
        self._flush: asyncio.Task[None] | None = None

    def _post(self, batch: list[str]) -> list[list[float]]:
        for attempt in range(3):
            try:
                resp = httpx.post(
                    f"{settings.OPENROUTER_BASE_URL}/embeddings",
                    headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                    json={"model": settings.EMBEDDING_MODEL, "input": batch, "encoding_format": "float"},
                    timeout=120,
                )
                resp.raise_for_status()
                return [d["embedding"] for d in sorted(resp.json()["data"], key=lambda d: d["index"])]
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError):
                if attempt == 2:
                    raise
                time.sleep(attempt + 1)
        raise AssertionError("không tới được đây")

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not settings.OPENROUTER_API_KEY:
            raise RuntimeError("Thiếu OPENROUTER_API_KEY để gọi embedding.")
        texts = [clean_text(t) for t in texts]
        return _check_dim([v for i in range(0, len(texts), _BATCH) for v in self._post(texts[i : i + _BATCH])])

    # ---- bản async cho đường tra cứu của lượt chat; pipeline / script vẫn dùng bản đồng bộ ở trên ----
    async def _apost(self, batch: list[str]) -> list[list[float]]:
        # client dùng chung: giữ kết nối tới OpenRouter thay vì bắt tay TLS lại mỗi câu tra; sống cùng tiến trình
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=120)
        for attempt in range(3):
            try:
                resp = await self._client.post(
                    f"{settings.OPENROUTER_BASE_URL}/embeddings",
                    headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                    json={"model": settings.EMBEDDING_MODEL, "input": batch, "encoding_format": "float"},
                )
                resp.raise_for_status()
                return [d["embedding"] for d in sorted(resp.json()["data"], key=lambda d: d["index"])]
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError):
                if attempt == 2:
                    raise
                await asyncio.sleep(attempt + 1)
        raise AssertionError("không tới được đây")

    async def _aembed(self, texts: list[str], size: int = _GATHER_MAX) -> list[list[float]]:
        if not settings.OPENROUTER_API_KEY:
            raise RuntimeError("Thiếu OPENROUTER_API_KEY để gọi embedding.")
        texts = [clean_text(t) for t in texts]
        parts = await asyncio.gather(*(self._apost(texts[i : i + size]) for i in range(0, len(texts), size)))
        return _check_dim([v for part in parts for v in part])

    async def _gather_embed(self, text: str) -> list[float]:
        """Một câu tra; các câu đến trong cùng cửa sổ `_GATHER_WINDOW` đi chung một request."""
        future: asyncio.Future[list[float]] = asyncio.get_running_loop().create_future()
        self._queue.append((text, future))
        if len(self._queue) >= _GATHER_MAX:
            self._send(self._queue)
            self._queue = []
        elif self._flush is None:
            self._flush = asyncio.create_task(self._flush_later())
        return await future

    async def _flush_later(self) -> None:
        await asyncio.sleep(_GATHER_WINDOW)
        self._flush = None
        if self._queue:
            self._send(self._queue)
            self._queue = []

    def _send(self, pending: list[tuple[str, asyncio.Future[list[float]]]]) -> None:
        async def run() -> None:
            # câu trùng (cùng query trong cùng lúc) chỉ gửi một lần
            unique = list(dict.fromkeys(text for text, _ in pending))
            try:
                vectors = dict(zip(unique, await self._aembed(unique), strict=True))
            except Exception as exc:  # noqa: BLE001  # chuyển lỗi cho từng câu tra đang chờ, không để task nền nuốt mất
                for _, future in pending:
                    if not future.done():
                        future.set_exception(exc)
                return
            for text, future in pending:
                if not future.done():
                    future.set_result(vectors[text])

        _keep_task(asyncio.create_task(run()))

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int, str]:
        """Trả (vector từng văn bản, số chiều, tên model)."""
        return self._embed(texts), settings.EMBEDDING_DIM, settings.EMBEDDING_MODEL

    def embed_query(self, text: str) -> list[float]:
        return self._embed([f"Instruct: {_QUERY_INSTRUCTION}\nQuery: {text}"])[0]

    async def aembed_query(self, text: str) -> list[float]:
        return await self._gather_embed(f"Instruct: {_QUERY_INSTRUCTION}\nQuery: {text}")

    def embed_term_queries(self, texts: list[str]) -> list[list[float]]:
        """Câu tả của người bệnh → vector để tìm thuật ngữ cùng nghĩa trong `QDRANT_KG_TERMS_COLLECTION`."""
        return self._embed([f"Instruct: {_TERM_INSTRUCTION}\nQuery: {t}" for t in texts])

    async def aembed_term_queries(self, texts: list[str]) -> list[list[float]]:
        return await self._aembed([f"Instruct: {_TERM_INSTRUCTION}\nQuery: {t}" for t in texts])


def _check_dim(vectors: list[list[float]]) -> list[list[float]]:
    if vectors and len(vectors[0]) != settings.EMBEDDING_DIM:
        raise RuntimeError(f"{settings.EMBEDDING_MODEL} trả {len(vectors[0])} chiều, khác EMBEDDING_DIM={settings.EMBEDDING_DIM}.")
    return vectors


# asyncio chỉ giữ tham chiếu yếu tới task: không giữ thì task gửi batch có thể bị dọn giữa chừng
_TASKS: set[asyncio.Task[None]] = set()


def _keep_task(task: asyncio.Task[None]) -> None:
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
