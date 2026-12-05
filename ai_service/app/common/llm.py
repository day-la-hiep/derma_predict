from functools import lru_cache
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config.settings import settings



def get_model(model: str | None = None, temperature: float | None = None) -> BaseChatModel:
    """`model` rỗng/None -> dùng `settings.AGENT_MODEL` (fallback toàn hệ thống); `temperature` None -> `settings.AGENT_TEMPERATURE`."""
    if temperature is None:
        temperature = settings.AGENT_TEMPERATURE
    return create_chat_model(model or settings.AGENT_MODEL, temperature)


def get_openrouter_provider() -> dict[str, Any] | None:
    # không ghim thì OpenRouter chia request cho nhiều nhà cung cấp, tốc độ dao động ~4 lần giữa các lần chạy
    order = [provider.strip() for provider in settings.OPENROUTER_PROVIDERS.split(",") if provider.strip()]
    if not order:
        return None
    # không bật require_parameters: langchain gửi kèm parallel_tool_calls (structured output kiểu function_calling)
    # mà Google / CoreWeave không khai báo hỗ trợ, OpenRouter sẽ trả 404; cả hai đều hỗ trợ structured output
    return {"provider": {"order": order, "allow_fallbacks": False}}


@lru_cache
def create_chat_model(model: str, temperature: float) -> BaseChatModel:
    if ":" not in model:
        raise ValueError(
            f'model="{model}" thiếu tiền tố provider (openrouter, gemini, openai, deepseek, '
            f'local; vd "openrouter:{model}") — xem agent/common/llm.py.'
        )
    provider = model.split(":", 1)[0]

    if provider == "openrouter":
        # OpenRouter: API tương thích OpenAI nên dùng `ChatOpenAI` với base_url + key riêng
        # (`model_provider="openai"` để `init_chat_model` không cắt tiếp tên model có "/" hoặc ":").
        return init_chat_model(
            model.split(":", 1)[1],
            model_provider="openai",
            temperature=temperature,
            base_url=settings.OPENROUTER_BASE_URL,
            api_key=settings.OPENROUTER_API_KEY,
            # chỉ ghim cho AGENT_MODEL: model khác (vd triage gemma-3-12b) không có trên các nhà cung cấp đã chọn
            extra_body=get_openrouter_provider() if model == settings.AGENT_MODEL else None,
        )

    if provider == "gemini":
        if not settings.GEMINI_API_KEY:
            raise ValueError('Provider "gemini" cần GEMINI_API_KEY.')
        return init_chat_model(
            model.split(":", 1)[1],
            model_provider="openai",
            temperature=temperature,
            base_url=settings.GEMINI_BASE_URL,
            api_key=settings.GEMINI_API_KEY,
        )

    if provider == "openai":
        # OpenAI thật (api.openai.com); OpenRouter dùng tiền tố "openrouter:" ở trên.
        if not settings.OPENAI_API_KEY:
            raise ValueError(
                'Provider "openai" cần OPENAI_API_KEY. Model qua OpenRouter dùng tiền tố '
                '"openrouter:" (vd "openrouter:google/gemma-4-26b-a4b-it").'
            )
        return init_chat_model(
            model.split(":", 1)[1],
            model_provider="openai",
            temperature=temperature,
            api_key=settings.OPENAI_API_KEY,
        )

    if provider == "local":
        # "local:medgemma:4b" -> tên model "medgemma:4b" (Ollama/vLLM). `model_provider` truyền rõ nên
        # `init_chat_model` không cắt tiếp dấu ":" trong tên.
        return init_chat_model(
            model.split(":", 1)[1],
            model_provider="openai",
            temperature=temperature,
            base_url=settings.LOCAL_LLM_BASE_URL,
            api_key=settings.LOCAL_LLM_API_KEY,
            timeout=settings.LOCAL_LLM_TIMEOUT,
        )

    if provider == "deepseek":
        # `reasoning`/`extra_body` tắt "thinking mode": model reasoning-hybrid của
        # DeepSeek (R1/V3.x trở lên) mặc định BẬT thinking, xung đột với tool_choice ép
        # cứng mà `with_structured_output(method="function_calling")` dùng (xem
        # `hybrid_retrieval/kg.py`, `reasoning/structured_llm_calls.py`) — lỗi thật đã gặp: "Thinking
        # mode does not support this tool_choice" (400). Agent này LUÔN cần tool-calling
        # đáng tin cậy nên phải tắt thinking, đổi lấy mất phần suy luận sâu của DeepSeek.
        return init_chat_model(
            model,
            temperature=temperature,
            api_key=settings.DEEPSEEK_API_KEY,
            extra_body={"thinking": {"type": "disabled"}},
        )

    raise ValueError(f'provider "{provider}" không hỗ trợ (openrouter, gemini, openai, local, deepseek).')
