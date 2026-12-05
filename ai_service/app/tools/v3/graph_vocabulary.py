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
    lines: list[str] = []
    printed_roles: set[str] = set()
    for slot in slots:
        role = SLOT_ROLES.get(slot, "")
        values = vocabulary.get(role, [])
        # scale và morphology chung vai trò LESION: in danh sách một lần
        if not values or role in printed_roles:
            continue
        printed_roles.add(role)
        lines.append(f"- {slot}: " + " · ".join(describe_graph_value(value) for value in values))
    return "\n".join(lines)


def describe_graph_value(value: dict[str, Any]) -> str:
    notes: list[str] = []
    if value.get("parent"):
        notes.append(f"thuộc {value['parent']}")
    # bản OCR lỗi ("nƣớc") trùng tên sau khi sửa ký tự: chỉ làm dài prompt
    synonyms: list[str] = []
    for synonym in value.get("synonyms") or []:
        if synonym.replace("ƣ", "ư").replace("Ƣ", "Ư") != value["name"]:
            synonyms.append(synonym)
    if synonyms:
        notes.append(f"còn gọi {', '.join(synonyms)}")
    if not notes:
        return value["name"]
    return f"{value['name']} ({'; '.join(notes)})"
