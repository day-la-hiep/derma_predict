import logging
from typing import Any

from app.deps import get_knowledge_client
from app.graph.v3.core_predict import SLOT_ROLES

logger = logging.getLogger(__name__)

# shortcut: cache cả tiến trình, graph thêm giá trị thì khởi động lại ai; cần cập nhật nóng thì thêm TTL
_cache: dict[str, list[dict[str, Any]]] = {}


async def get_graph_vocabulary() -> dict[str, list[dict[str, Any]]]:
    if not _cache:
        try:
            _cache.update(await get_knowledge_client().get_core_vocabulary())
        except Exception as exc:  # noqa: BLE001
            logger.warning("không lấy được từ vựng graph, prompt trích dữ kiện chạy không có danh sách giá trị: %s", exc)
    return _cache


def render_graph_values(vocabulary: dict[str, list[dict[str, Any]]], slots: tuple[str, ...] = tuple(SLOT_ROLES)) -> str:
    lines, seen = [], set()
    for slot in slots:
        role = SLOT_ROLES.get(slot, "")
        values = vocabulary.get(role, [])
        if not values or role in seen:  # scale và morphology chung vai trò LESION: in danh sách một lần
            continue
        seen.add(role)
        def describe(v: dict[str, Any]) -> str:
            extra = [f"thuộc {v['parent']}"] if v.get("parent") else []
            # bản OCR lỗi ("nƣớc") trùng tên sau khi sửa ký tự: chỉ làm dài prompt
            synonyms = [s for s in v.get("synonyms") or [] if s.replace("ƣ", "ư").replace("Ƣ", "Ư") != v["name"]]
            extra += [f"còn gọi {', '.join(synonyms)}"] if synonyms else []
            return f"{v['name']} ({'; '.join(extra)})" if extra else v["name"]
        lines.append(f"- {slot}: " + " · ".join(describe(v) for v in values))
    return "\n".join(lines)
