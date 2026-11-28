"""Bounded context Tài liệu: sách / guideline số hoá qua pipeline ingest."""


from pydantic import BaseModel, field_validator

from app.dto.base.shared import File


class DocumentChunk(BaseModel):
    """Một đoạn chunk theo khung mục lục của `Document` — CHỈ tồn tại khi `Document.type ==
    "book"` (các loại khác không qua pipeline chunk). Nguồn:
    `pipeline/document_ingest/stages/step3_chunks.py::build_chunks` (`chunks.jsonl`)."""

    chunk_id: str
    seq: int
    document_id: str
    text: str
    context_text: str
    toc_path: list[str] = []
    toc_node_ids: list[str] = []
    figure_ids: list[
        str
    ] = []  # ảnh nằm trong khoảng trang của chunk (xem `DocumentFigure`)
    level: int
    pages_hint: list[int]
    boundary: bool
    suspect: bool
    page_start: int
    page_end: int
    page_printed_start: int
    page_printed_end: int
    tokens: int
    chars: int


class DocumentFigure(BaseModel):
    """Một ảnh (hình minh hoạ, sơ đồ, biểu đồ) được trích từ trang của `Document` type "book". Nguồn: bước Đọc nội dung
    (Mistral OCR) -> `figures.json`. `caption` là chữ chú thích đi kèm trong sách để tìm kiếm, không phải mô tả do AI sinh."""

    figure_id: str
    document_id: str
    page: int
    seq: int
    bbox: list[float] | None = None  # [trái, trên, phải, dưới] trên trang PDF
    image_file: File
    caption: str = ""


class NewDocument(BaseModel):
    """Đầu vào tạo tài liệu mới — validate tại đây. Mã tài liệu do DB sinh khi tạo."""

    title: str

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Vui lòng nhập tên tài liệu.")
        return v
