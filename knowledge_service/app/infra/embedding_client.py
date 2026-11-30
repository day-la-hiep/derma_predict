import asyncio
import logging
import time

import httpx

from app.config.settings import settings
from app.infra.text_clean import clean_text

logger = logging.getLogger(__name__)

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


def get_endpoint() -> tuple[str, str]:
    if not settings.OPENROUTER_API_KEY:
        raise RuntimeError("Thiếu OPENROUTER_API_KEY để gọi embedding.")
    return f"{settings.OPENROUTER_BASE_URL}/embeddings", settings.OPENROUTER_API_KEY


def build_query(instruction: str, text: str) -> str:
    return f"Instruct: {instruction}\nQuery: {text}"


class EmbeddingClient:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None
        self.dim, self.model = settings.EMBEDDING_DIM, settings.EMBEDDING_MODEL
        self._queue: list[tuple[str, asyncio.Future[list[float]]]] = []
        self._flush: asyncio.Task[None] | None = None

    def post_batch(self, batch: list[str]) -> list[list[float]]:
        for attempt in range(6):
            try:
                url, key = get_endpoint()
                resp = httpx.post(
                    url, headers={"Authorization": f"Bearer {key}"},
                    json={"model": settings.EMBEDDING_MODEL, "input": batch, "encoding_format": "float"},
                    timeout=120,
                )
                resp.raise_for_status()
                return parse_embeddings(resp.json())
            except httpx.HTTPStatusError as exc:
                # bị giới hạn tốc độ: chờ lâu dần thay vì làm hỏng cả lượt nhúng lại
                if exc.response.status_code != 429 or attempt == 5:
                    raise
                logger.warning("embedding bị giới hạn tốc độ (429), chờ %d giây", 2 ** (attempt + 2))
                time.sleep(2 ** (attempt + 2))
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError):
                if attempt >= 2:
                    raise
                time.sleep(attempt + 1)
        raise AssertionError("không tới được đây")

    def embed_in_batches(self, texts: list[str]) -> list[list[float]]:
        texts = [clean_text(text) for text in texts]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH):
            vectors.extend(self.post_batch(texts[start : start + _BATCH]))
        return check_dimension(vectors)

    # ---- bản async: lượt chat và pipeline sách (bước Lưu kho); script vẫn dùng bản đồng bộ ở trên ----
    async def post_batch_async(self, batch: list[str]) -> list[list[float]]:
        # client dùng chung để giữ kết nối tới OpenRouter; tạo lại khi đổi event loop (run_stage gọi asyncio.run mỗi lần)
        loop = asyncio.get_running_loop()
        if self._client is None or self._client_loop is not loop:
            self._client, self._client_loop = httpx.AsyncClient(timeout=120), loop
        for attempt in range(6):
            try:
                url, key = get_endpoint()
                resp = await self._client.post(
                    url, headers={"Authorization": f"Bearer {key}"},
                    json={"model": settings.EMBEDDING_MODEL, "input": batch, "encoding_format": "float"},
                )
                resp.raise_for_status()
                return parse_embeddings(resp.json())
            except httpx.HTTPStatusError as exc:
                # pipeline gửi nhiều lô song song nên dễ bị giới hạn tốc độ: chờ lâu dần như bản đồng bộ
                if exc.response.status_code != 429 or attempt == 5:
                    raise
                logger.warning("embedding bị giới hạn tốc độ (429), chờ %d giây", 2 ** (attempt + 2))
                await asyncio.sleep(2 ** (attempt + 2))
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError):
                if attempt >= 2:
                    raise
                await asyncio.sleep(attempt + 1)
        raise AssertionError("không tới được đây")

    async def embed_in_batches_async(self, texts: list[str], size: int = _GATHER_MAX) -> list[list[float]]:
        texts = [clean_text(text) for text in texts]
        batches = [texts[start : start + size] for start in range(0, len(texts), size)]
        batch_vectors = await asyncio.gather(*(self.post_batch_async(batch) for batch in batches))
        vectors: list[list[float]] = []
        for part in batch_vectors:
            vectors.extend(part)
        return check_dimension(vectors)

    async def queue_for_embedding(self, text: str) -> list[float]:
        """Một câu tra; các câu đến trong cùng cửa sổ `_GATHER_WINDOW` đi chung một request."""
        future: asyncio.Future[list[float]] = asyncio.get_running_loop().create_future()
        self._queue.append((text, future))
        if len(self._queue) >= _GATHER_MAX:
            self.send_pending(self._queue)
            self._queue = []
        elif self._flush is None:
            self._flush = asyncio.create_task(self.flush_queue_later())
        return await future

    async def flush_queue_later(self) -> None:
        await asyncio.sleep(_GATHER_WINDOW)
        self._flush = None
        if self._queue:
            self.send_pending(self._queue)
            self._queue = []

    def send_pending(self, pending: list[tuple[str, asyncio.Future[list[float]]]]) -> None:
        async def run() -> None:
            # câu trùng (cùng query trong cùng lúc) chỉ gửi một lần
            unique = list(dict.fromkeys(text for text, _ in pending))
            try:
                vectors = dict(zip(unique, await self.embed_in_batches_async(unique), strict=True))
            except Exception as exc:  # noqa: BLE001  # chuyển lỗi cho từng câu tra đang chờ, không để task nền nuốt mất
                for _, future in pending:
                    if not future.done():
                        future.set_exception(exc)
                return
            for text, future in pending:
                if not future.done():
                    future.set_result(vectors[text])

        keep_task_alive(asyncio.create_task(run()))

    async def aembed(self, texts: list[str]) -> list[list[float]]:
        return await self.embed_in_batches_async(texts, _BATCH)

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int, str]:
        """Trả (vector từng văn bản, số chiều, tên model)."""
        return self.embed_in_batches(texts), settings.EMBEDDING_DIM, settings.EMBEDDING_MODEL

    def embed_query(self, text: str) -> list[float]:
        return self.embed_in_batches([build_query(_QUERY_INSTRUCTION, text)])[0]

    async def aembed_query(self, text: str) -> list[float]:
        return await self.queue_for_embedding(build_query(_QUERY_INSTRUCTION, text))

    def embed_term_queries(self, texts: list[str]) -> list[list[float]]:
        """Câu tả của người bệnh → vector để tìm thuật ngữ cùng nghĩa trong `QDRANT_KG_TERMS_COLLECTION`."""
        return self.embed_in_batches([build_query(_TERM_INSTRUCTION, t) for t in texts])

    async def aembed_term_queries(self, texts: list[str]) -> list[list[float]]:
        return await self.embed_in_batches_async([build_query(_TERM_INSTRUCTION, t) for t in texts])


def parse_embeddings(response: dict) -> list[list[float]]:
    # API có thể trả không theo thứ tự đầu vào: xếp lại theo `index`
    items = sorted(response["data"], key=lambda item: item.get("index", 0))
    return [item["embedding"] for item in items]


def check_dimension(vectors: list[list[float]]) -> list[list[float]]:
    if vectors and len(vectors[0]) != settings.EMBEDDING_DIM:
        raise RuntimeError(f"{settings.EMBEDDING_MODEL} trả {len(vectors[0])} chiều, khác EMBEDDING_DIM={settings.EMBEDDING_DIM}.")
    return vectors


# asyncio chỉ giữ tham chiếu yếu tới task: không giữ thì task gửi batch có thể bị dọn giữa chừng
_TASKS: set[asyncio.Task[None]] = set()


def keep_task_alive(task: asyncio.Task[None]) -> None:
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
