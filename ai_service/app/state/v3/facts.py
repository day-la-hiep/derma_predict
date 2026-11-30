from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["text", "image", "history"]
Assertion = Literal["present", "absent", "family", "history"]
# Slot đơn trị giống graph theo dõi (COLOR, SITE, CONFIGURATION, DISTRIBUTION, HAS_COURSE).
_SINGLE_SLOTS = {"color", "location", "configuration", "distribution", "duration"}


class Onset(BaseModel):
    """Lúc chi tiết bắt đầu, tính lùi từ lúc gửi tin; knowledge đổi ra mốc thời gian (code tính, model không cộng trừ ngày)."""

    phrase: str = Field(default="", max_length=40, description="Cụm thời gian nguyên văn của người bệnh, vd 'từ sáng', 'tối qua', '2 ngày nay'")
    ago: int = Field(default=0, ge=0, le=1000, description="Số đơn vị tính lùi từ lúc gửi tin; 0 = hôm nay / ngay lúc này")
    unit: Literal["hour", "day", "week", "month", "year"] = "day"

    def get_part(self) -> str | None:
        """Buổi trong ngày suy từ cụm nguyên văn: model thử nghiệm bỏ trống trường buổi dù prompt có ví dụ, nhưng chép cụm thì đúng."""
        phrase = self.phrase.lower()
        for words, part in _PARTS:
            if any(word in phrase for word in words):
                return part
        return None


# thứ tự quan trọng: "trưa" trước "sáng" không trùng; "khuya"/"đêm" tách khỏi "tối"
_PARTS = ((("sáng",), "morning"), (("trưa",), "noon"), (("chiều",), "afternoon"), (("đêm", "khuya"), "night"), (("tối",), "evening"))


class Fact(BaseModel):
    slot: str
    text: str
    # Tên tiếng Anh y khoa do bước trích điền: chuẩn hoá giá trị graph, truy vấn hybrid search, khớp từ khoá dấu hiệu nguy hiểm.
    text_en: str = ""
    # Id node giá trị graph (Lesion, Color…; chỉ slot có vai trò graph), chuẩn hoá một lần ở intake; so khớp graph và graph theo dõi dùng lại id này.
    graph_id: str | None = None
    source: Source
    assertion: Assertion = "present"
    # Tin nhắn (lời kể), khoá ảnh (ảnh) hoặc id fact hồ sơ (history) sinh ra dữ kiện; rỗng khi không xác định được.
    source_ref: str = ""
    # Nhóm tổn thương trong hội thoại (`<tin nhắn>:<khoá>`, `image:<khoá ảnh>:<k>`); fact history để trống, id PtPresentation nằm trên graph.
    presentation_id: str | None = None
    # nhóm tổn thương đã biết mà nhóm này là trạng thái biến đổi của nó (mụn nước -> vảy tiết); graph bệnh nhân nối EVOLVES_TO
    evolves_from: str | None = None
    onset: Onset | None = None


def get_fact_key(fact: Fact) -> tuple[str, str]:
    # Cùng node graph (vd "đỏ" và "đỏ tươi") là cùng dữ kiện.
    return fact.slot, fact.graph_id or fact.text.strip().lower()


def merge_facts(known: list[Fact], new: list[Fact]) -> list[Fact]:
    """Gộp tăng dần; fact cùng khoá chỉ bị thay khi bệnh nhân tự nói lại (đính chính)."""
    def merge_key(fact: Fact) -> tuple[str | None, str, str, str | None]:
        slot, name = get_fact_key(fact)
        assertion = fact.assertion if fact.presentation_id else None
        return fact.presentation_id, slot, name, assertion

    def is_replaced(old: Fact, fact: Fact) -> bool:
        # Lời kể mới về cùng tổn thương thay lời kể cũ: đổi có/không ("hết ngứa") hoặc đổi giá trị slot đơn trị ("đổi sang vàng").
        if fact.source != "text" or old.source != "text" or not fact.presentation_id:
            return False
        if old.presentation_id != fact.presentation_id or old.slot != fact.slot:
            return False
        return (fact.slot in _SINGLE_SLOTS and fact.assertion == "present") or get_fact_key(old) == get_fact_key(fact)

    merged: dict[tuple[str | None, str, str, str | None], Fact] = {}
    for fact in known:
        merged[merge_key(fact)] = fact
    for fact in new:
        key = merge_key(fact)
        if key in merged and fact.source != "text":
            continue
        for old_key, old_fact in list(merged.items()):
            if is_replaced(old_fact, fact):
                del merged[old_key]
        merged[key] = fact
    return list(merged.values())
