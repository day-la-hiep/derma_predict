import asyncio
import hashlib
import json
import logging
import re
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any, Protocol


logger = logging.getLogger(__name__)


def sha(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class LLMError(RuntimeError):
    pass


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


# Lỗi LLM hay mắc: thiếu dấu nháy đóng của khoá ("confidence: 0.9 -> "confidence": 0.9).
_MISSING_KEY_QUOTE = re.compile(r'"(\w+):\s*(?=[\d"\[{tfn-])')


def repair_json_text(text: str) -> str:
    return _MISSING_KEY_QUOTE.sub(r'"\1": ', text)


def extract_json(text: str) -> Any:
    """Lấy JSON trong câu trả lời"""
    text = _FENCE.sub("", text.strip())
    m = re.search(r"[\[{]", text)
    if m is None:
        raise LLMError(f"không tìm thấy JSON trong phản hồi: {text[:200]!r}")
    dec = json.JSONDecoder()
    body = text[
        m.start() :
    ]  # bỏ lời dẫn trước JSON; chỉ thử từ ký tự { / [ ĐẦU TIÊN
    for candidate in (body, repair_json_text(body)):
        try:
            obj, _ = dec.raw_decode(candidate)
            return obj
        except json.JSONDecodeError:
            continue
    raise LLMError(
        f"JSON không hợp lệ trong phản hồi ({len(text)} ký tự): {text[:120]!r}..."
    )


def get_content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            p if isinstance(p, str) else str(p.get("text", ""))
            for p in content
            if isinstance(p, (str, dict))
        )
    return str(content)


class BlobCache(Protocol):
    """Kho bytes theo tên cho cache phản hồi (vd `FileStoreService.scoped("_cache/llm/")`)."""

    def get_bytes(self, name: str) -> bytes | None: ...

    def put_bytes(
        self, name: str, data: bytes, content_type: str | None = None
    ) -> None: ...


class LLMClient:
    def __init__(
        self,
        model: str = "",
        *,
        cache: BlobCache | None = None,
        fn: Callable[[str, str], str] | None = None,
    ):
        """Cache phản hồi theo hash"""
        self.model_id = model
        self._cache = cache
        self._fn = fn
        self._model: Any = None
        self._lock = threading.Lock()
        self.stats = {
            "calls": 0,
            "cache_hits": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "failures": 0,
        }

    # ---- model ----
    def get_model_name(self) -> str:
        from app.config.settings import settings

        return self.model_id or settings.AGENT_MODEL

    def invoke_model(self, system: str, user: str) -> str:
        if self._fn is not None:
            return self._fn(system, user)
        from langchain_core.messages import HumanMessage, SystemMessage

        if self._model is None:
            from app.infra.llm import get_model

            self._model = get_model(self.get_model_name())
        resp = self._model.invoke(
            [SystemMessage(content=system), HumanMessage(content=user)]
        )
        usage = getattr(resp, "usage_metadata", None) or {}
        with self._lock:
            self.stats["input_tokens"] += int(usage.get("input_tokens", 0))
            self.stats["output_tokens"] += int(usage.get("output_tokens", 0))
        return get_content_text(resp.content)

    # ---- cache ----
    def get_cache_key(self, key: str) -> str:
        return f"{key[:2]}/{key}.json"

    def read_cache(self, key: str) -> str | None:
        if self._cache is None:
            return None
        cached_bytes = self._cache.get_bytes(self.get_cache_key(key))
        return None if cached_bytes is None else cached_bytes.decode("utf-8")

    def write_cache(self, key: str, text: str) -> None:
        if self._cache is not None:
            self._cache.put_bytes(self.get_cache_key(key), text.encode("utf-8"), "application/json")

    @asynccontextmanager
    async def json_session(self, *, timeout: float, concurrency: int):
        """Mở một kết nối HTTP async dùng chung cho các lượt trích."""
        from httpx import AsyncClient, Limits
        from langchain_core.messages import HumanMessage, SystemMessage

        from app.infra.llm import create_model

        from app.config.settings import settings

        model_key = "fake" if self._fn is not None else self.get_model_name()
        async with AsyncClient(limits=Limits(max_connections=concurrency, max_keepalive_connections=concurrency)) as http:
            model = None
            if self._fn is None:
                model = create_model(model_key, timeout=timeout, max_retries=0, http_async_client=http,
                                     pinned_provider=settings.GRAPH_LLM_PROVIDER)

            async def call(system: str, user: str) -> Any:
                key = sha(model_key, system, user)
                cached = await asyncio.to_thread(self.read_cache, key) if self._cache else None
                if cached is not None:
                    try:
                        data = extract_json(json.loads(cached)["response"])
                    except (json.JSONDecodeError, KeyError, LLMError) as exc:
                        logger.warning("Bỏ cache LLM hỏng %s, gọi lại model: %s", key, exc)
                    else:
                        self.stats["cache_hits"] += 1
                        return data

                last_error: Exception | None = None
                for attempt in range(2):
                    prompt = user + _RETRY_NUDGE if attempt else user
                    self.stats["calls"] += 1
                    try:
                        async with asyncio.timeout(timeout):
                            if model is None:
                                response_text = await asyncio.to_thread(self.invoke_model, system, prompt)
                            else:
                                reply = await model.ainvoke([SystemMessage(content=system), HumanMessage(content=prompt)])
                                usage = reply.usage_metadata or {}  # pyright: ignore[reportAttributeAccessIssue]
                                self.stats["input_tokens"] += int(usage.get("input_tokens", 0))
                                self.stats["output_tokens"] += int(usage.get("output_tokens", 0))
                                response_text = get_content_text(reply.content)
                        data = extract_json(response_text)
                    except Exception as exc:
                        self.stats["failures"] += 1
                        last_error = exc
                        if not attempt:
                            await asyncio.sleep(1)
                        continue
                    if self._cache:
                        await asyncio.to_thread(self.write_cache, key, json.dumps({"model": model_key, "response": response_text}, ensure_ascii=False))
                    return data
                raise LLMError(f"LLM thất bại sau 2 lần ({type(last_error).__name__}): {last_error}")

            yield call

    def complete_json(
        self, system: str, user: str, *, name: str = "", retries: int = 2
    ) -> Any:
        model_key = "fake" if self._fn is not None else self.get_model_name()
        key = sha(model_key, system, user)
        response_text: str | None = None
        cached = self.read_cache(key)
        if cached is not None:
            try:
                response_text = json.loads(cached)["response"]
                with self._lock:
                    self.stats["cache_hits"] += 1
            except (json.JSONDecodeError, KeyError):
                response_text = None

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            if response_text is None:
                try:
                    response_text = self.invoke_model(
                        system, user if attempt == 0 else user + _RETRY_NUDGE
                    )
                except Exception as e:  # lỗi mạng/API: thử lại
                    last_err = e
                    with self._lock:
                        self.stats["failures"] += 1
                    continue
                with self._lock:
                    self.stats["calls"] += 1
            try:
                data = extract_json(response_text)
            except LLMError as e:
                last_err = e
                response_text = None  # đừng cache phản hồi hỏng
                continue
            if cached is None:
                self.write_cache(
                    key,
                    json.dumps(
                        {"model": model_key, "name": name, "response": response_text},
                        ensure_ascii=False,
                    ),
                )
            return data
        raise LLMError(
            f"LLM thất bại sau {retries + 1} lần ({name}): {last_err}"
        )


_RETRY_NUDGE = (
    "\n\nCHỈ trả về một JSON hợp lệ, không thêm lời dẫn hay markdown."
)
