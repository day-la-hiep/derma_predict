"""Cấu hình của một tài liệu"""
from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractionConfig(_Model):
    # profile cũ còn key của engine pdftotext/docling đã bỏ: bỏ qua thay vì báo lỗi
    model_config = ConfigDict(extra="ignore")

    chunk_pages: int = Field(default=20, ge=1, le=100)  # số trang mỗi lần gọi Mistral OCR (có checkpoint, huỷ được)
    noise_pages: list[str] = []  # "1-30", "937-968": bỏ qua hoàn toàn khi chunk
    page_offset: int = 0  # số trang in = trang PDF + offset, chỉ dùng khi không đọc được số trang in từ chữ


class LLMConfig(_Model):
    enabled: bool = True
    # "openrouter:<tên model>". Rỗng = `settings.AGENT_MODEL`.
    model: str = ""


class ChunkingConfig(_Model):
    max_tokens: int = Field(default=400, ge=50, le=4000)  # ước lượng, không phải tokenizer thật
    min_tokens: int = Field(default=60, ge=0, le=1000)  # chunk nhỏ hơn số này vào hàng đợi xem lại
    # Chunk không bao giờ vượt ranh giới của mục có cấp <= số này (0 part, 1 section, 2 mục, 3 mục con).
    boundary_level: int = Field(default=3, ge=0, le=3)
    breadcrumb: bool = True  # thêm đường dẫn mục lục vào `context_text` (dùng khi embed)



class Profile(_Model):
    document_id: str
    language: str = "en"
    extraction: ExtractionConfig = ExtractionConfig()
    llm: LLMConfig = LLMConfig()
    chunking: ChunkingConfig = ChunkingConfig()
