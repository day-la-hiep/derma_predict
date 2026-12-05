from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.tools.hybrid_retrieval.fusion import book_result


@dataclass(frozen=True)
class Corpus:
    name: str  # khớp `corpus` của knowledge `/internal/search/*`
    id_key: str  # khoá payload định danh một kết quả, dùng để khử trùng khi trộn các nhánh
    to_result: Callable[[dict[str, Any]], dict[str, Any]]  # đổi payload thành kết quả trả cho model


DOCUMENT_CORPUS = Corpus(name="document", id_key="chunk_id", to_result=book_result)
