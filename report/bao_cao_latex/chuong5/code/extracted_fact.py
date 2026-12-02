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

# ...

def build_facts(slots: list[Slot], message_ids: list[str], image_keys: list[str]) -> list[Fact]:
    facts: list[Fact] = []
    for index, slot in enumerate(slots):
        refs = message_ids if slot.source == "text" else image_keys
        source_ref = refs[slot.ref - 1] if 1 <= slot.ref <= len(refs) else ""
        # ...
        facts.append(Fact(
            slot=slot.slot, text=slot.text.strip(), text_en=slot.text_en.strip(), source=slot.source,
            assertion=slot.assertion, source_ref=source_ref, presentation_id=presentation_id, onset=slot.onset,
        ))
    return facts
