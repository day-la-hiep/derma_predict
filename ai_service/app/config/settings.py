
import logging
from pathlib import Path
from typing import Literal

from derma_shared.settings import SharedSettings

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(SharedSettings):
    PROJECT_NAME: str = "Derma AI Service"
    PORT: int = 3055

    # `/internal/*` của ai và mọi lời gọi sang service khác dùng header `X-Internal-Key`
    INTERNAL_API_KEY: str = "derma-internal-key-change-in-production"
    CONSULTATION_URL: str = "http://localhost:3052"
    CLINICAL_URL: str = "http://localhost:3053"
    KNOWLEDGE_URL: str = "http://localhost:3054"

    # DB riêng của ai: chỉ chứa schema `langgraph` (checkpoint hội thoại)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/ai"

    # Ảnh đính kèm tin nhắn nằm ở bucket này; agent chỉ đọc (phân loại ảnh)
    MINIO_BUCKET: str = "derma-attachments"

    # rẻ hơn qwen3-reranker-8b ~10 lần (2026-11-22: $0.02 so với $0.20 / 1 triệu token); đổi model thì đo lại ngưỡng trong tools/v3/guideline_search.py
    # rỗng = tắt rerank, giữ thứ tự RRF
    RERANKER_MODEL: str = "mongodb/rerank-2.5-lite"
    AGENT_MODEL: str = "gemini:gemini-3.5-flash"
    AGENT_TEMPERATURE: float = 0.3
    AGENT_MODEL_CHOICES: dict[str, str] = {
        "gemini-3.5-flash": "gemini:gemini-3.5-flash",
        "deepseek-v4-pro": "deepseek:deepseek-v4-pro",
        "deepseek-v4-flash": "deepseek:deepseek-flash",
        "gemma4-26b": "openrouter:google/gemma-4-26b-a4b-it",
    }
    AGENT_DEFAULT_MODEL_ID: str = "gemini-3.5-flash"
    AGENT_TRIAGE_ENABLED: bool = True
    # Phiên bản graph tiền chẩn đoán; v2 giữ lại để đối chiếu (`app/graph/registry.py`).
    AGENT_PRE_DIAGNOSIS_VERSION: Literal["v3"] = "v3"
    # Rỗng = không ghi; có giá trị thì ghi kết quả từng node ra `<dir>/<conversation_id>.jsonl` (chứa dữ liệu y tế, để trong /tmp của repo).
    AGENT_STEP_LOG_DIR: str = ""
    AGENT_TRIAGE_MODEL: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_API_KEY: str = ""
    # nhà cung cấp OpenRouter cố định cho AGENT_MODEL (model khác không ghim), thứ tự ưu tiên, phẩy ngăn cách (vd "Google,CoreWeave"); rỗng = OpenRouter tự chọn
    OPENROUTER_PROVIDERS: str = ""
    OPENAI_API_KEY: str = ""
    # Gemini API của Google (endpoint tương thích OpenAI), tiền tố "gemini:"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    GEMINI_API_KEY: str = ""
    DEEPSEEK_API_KEY: str = ""
    LOCAL_LLM_BASE_URL: str = "http://localhost:11434/v1"
    LOCAL_LLM_API_KEY: str = "local"
    LOCAL_LLM_TIMEOUT: float = 300.0
    SKIN_CNN_MODEL_DIR: str = str(
        _REPO_ROOT / "ml" / "model" / "model_output"
    )
    SKIN_CNN_DEFAULT_MODEL: str = "efficientnet-b0"
    SKIN_CNN_MODELS: dict[str, str] = {
        "resnet18-baseline": "ResNet18_Baseline_best.pth",
        "resnet18-amkc": "ResNet18_AMKC_best.pth",
        "resnet50": "ResNet50_best.pth",
        "efficientnet-b0": "EfficientNetB0_best.pth",
        "densenet121": "DenseNet121_best.pth",
    }
    AGENT_VISION_MODEL: str = ""
    AGENT_VISION_TIMEOUT: float = 120.0


settings = Settings()


def log_startup_infra() -> None:
    logger = logging.getLogger("infra")
    logger.info("PostgreSQL -> %s (schema langgraph)", settings.DATABASE_URL.split("@")[-1])
    logger.info("Redis      -> %s:%s/db%s", settings.REDIS_HOST, settings.REDIS_PORT, settings.REDIS_DB)
    logger.info("MinIO      -> %s (bucket=%s)", settings.MINIO_ENDPOINT, settings.MINIO_BUCKET)
    logger.info("Knowledge  -> %s | Clinical -> %s | Consultation -> %s", settings.KNOWLEDGE_URL, settings.CLINICAL_URL, settings.CONSULTATION_URL)
