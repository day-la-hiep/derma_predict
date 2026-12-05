"""Cấu hình service knowledge: kế thừa phần dùng chung từ `derma_shared`, thêm Postgres/Qdrant/Neo4j/LLM của riêng nó."""

import logging

from derma_shared.settings import SharedSettings
from pydantic import Field


class Settings(SharedSettings):
    PROJECT_NAME: str = "Derma Knowledge Service"
    DEBUG: bool = False
    PORT: int = 3054
    API_V1_PREFIX: str = "/api/v1"

    # Gọi `/internal/*`: service khác gửi kèm header `X-Internal-Key`
    INTERNAL_API_KEY: str = "derma-internal-key-change-in-production"
    # Địa chỉ clinical để đồng bộ lại đồ thị bệnh nhân (`GET /internal/finalize-reports`)
    CLINICAL_URL: str = "http://localhost:3053"

    # DB riêng của service (migration khởi tạo viết tay trong `migrations/`)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/knowledge"

    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    # v4: Qwen3-Embedding-8B (4096 chiều); collection cũ khác số chiều nên không dùng lại được
    QDRANT_DOCUMENT_COLLECTION: str = "derma_document_chunks_v4"

    NEO4J_URL: str = ""
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = ""

    # Chỉ các script tạo ontology và kiểm bảng bệnh đọc đồ thị PrimeKG/DermO.
    PRIMEKG_NEO4J_URL: str = "bolt://localhost:7687"
    PRIMEKG_NEO4J_USER: str = "neo4j"
    PRIMEKG_NEO4J_PASSWORD: str = "derma12345"

    MINIO_DOCUMENTS_BUCKET: str = "derma-documents"

    # engine "mistral" của bước đọc nội dung sách (OCR qua API, tính tiền theo trang)
    MISTRAL_API_KEY: str = ""
    MISTRAL_OCR_MODEL: str = "mistral-ocr-latest"

    # Provider LLM và embedding (OpenRouter), dùng cho trích graph và bước index
    EMBEDDING_MODEL: str = "qwen/qwen3-embedding-8b"
    EMBEDDING_DIM: int = 4096
    AGENT_MODEL: str = "openrouter:google/gemma-4-26b-a4b-it"
    AGENT_TEMPERATURE: float = 0.3
    # Request LLM treo (mạng hoặc model sinh lặp) không được chặn worker mãi; quá hạn thì LLMClient thử lại
    LLM_TIMEOUT_SECONDS: float = 300
    GRAPH_LLM_CONCURRENCY: int = Field(default=8, ge=1, le=32)
    GRAPH_LLM_TIMEOUT_SECONDS: float = Field(default=75, gt=0)
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_API_KEY: str = ""
    # Model trích graph từ sách; rỗng = AGENT_MODEL. Gọi thẳng Google: "gemini:<tên>", vd "gemini:gemini-3.8-flash"
    GRAPH_LLM_MODEL: str = ""
    # nhà cung cấp OpenRouter cố định cho model trích graph (không fallback), để chất lượng/tốc độ ổn định giữa các lần chạy; rỗng = OpenRouter tự chọn
    GRAPH_LLM_PROVIDER: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    GEMINI_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_API_KEY: str = ""


settings = Settings()


def log_startup_infra() -> None:
    logger = logging.getLogger("infra")
    logger.info("PostgreSQL -> %s", settings.DATABASE_URL.split("@")[-1])
    logger.info("Redis      -> %s:%s/db%s", settings.REDIS_HOST, settings.REDIS_PORT, settings.REDIS_DB)
    logger.info("RabbitMQ   -> %s", settings.RABBITMQ_URL.split("@")[-1])
    logger.info("Qdrant     -> %s (chunk sách: %s)", settings.QDRANT_URL, settings.QDRANT_DOCUMENT_COLLECTION)
    logger.info("graph Neo4j   -> %s", settings.NEO4J_URL or "chưa cấu hình")
    logger.info("MinIO      -> %s (bucket=%s)", settings.MINIO_ENDPOINT, settings.MINIO_DOCUMENTS_BUCKET)
