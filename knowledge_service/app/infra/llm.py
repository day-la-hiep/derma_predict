"""Model LLM (OpenRouter)"""

from functools import lru_cache

from httpx import AsyncClient
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config.settings import settings


@lru_cache
def get_model(model: str | None = None) -> BaseChatModel:
    """`model` dạng "openrouter:<tên>"; rỗng -> `settings.AGENT_MODEL`."""
    return create_model(model)


def create_model(
    model: str | None = None, *, timeout: float | None = None,
    max_retries: int = 2, http_async_client: AsyncClient | None = None,
) -> BaseChatModel:
    provider, _, name = (model or settings.AGENT_MODEL).partition(":")
    if provider != "openrouter" or not name:
        raise ValueError(f'model="{model}" phải có dạng "openrouter:<tên>", vd "openrouter:google/gemma-4-26b-a4b-it".')
    # `model_provider="openai"` để `init_chat_model` không cắt tên model có "/" hoặc ":"
    return init_chat_model(name, model_provider="openai", temperature=settings.AGENT_TEMPERATURE,
                           base_url=settings.OPENROUTER_BASE_URL, api_key=settings.OPENROUTER_API_KEY,
                           timeout=timeout or settings.LLM_TIMEOUT_SECONDS, max_retries=max_retries,
                           http_async_client=http_async_client)
