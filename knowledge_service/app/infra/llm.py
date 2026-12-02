"""Model LLM (OpenRouter hoặc Gemini API)"""

from functools import lru_cache

from httpx import AsyncClient
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config.settings import settings


@lru_cache
def get_model(model: str | None = None) -> BaseChatModel:
    """`model` dạng "openrouter:<tên>" | "gemini:<tên>"; rỗng -> `settings.AGENT_MODEL`."""
    return create_model(model)


def create_model(
    model: str | None = None, *, timeout: float | None = None,
    max_retries: int = 2, http_async_client: AsyncClient | None = None,
) -> BaseChatModel:
    provider, _, name = (model or settings.AGENT_MODEL).partition(":")
    # cả hai đều có endpoint kiểu OpenAI
    endpoints = {"openrouter": (settings.OPENROUTER_BASE_URL, settings.OPENROUTER_API_KEY),
                 "gemini": (settings.GEMINI_BASE_URL, settings.GEMINI_API_KEY)}
    if provider not in endpoints or not name:
        raise ValueError(f'model="{model}" phải có dạng "openrouter:<tên>" hoặc "gemini:<tên>", vd "gemini:gemini-3.8-flash".')
    base_url, api_key = endpoints[provider]
    # `model_provider="openai"` để `init_chat_model` không cắt tên model có "/" hoặc ":"
    return init_chat_model(name, model_provider="openai", temperature=settings.AGENT_TEMPERATURE,
                           base_url=base_url, api_key=api_key,
                           timeout=timeout or settings.LLM_TIMEOUT_SECONDS, max_retries=max_retries,
                           http_async_client=http_async_client)
