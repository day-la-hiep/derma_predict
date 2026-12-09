async def generate_diagnosis_report(body: DiagnosisReportInput, knowledge: KnowledgeClient) -> dict:
    # Tên bệnh lấy lại từ graph, không dùng tên tự do của client để viết kết luận.
    profiles = await knowledge._post("/internal/graph/expand-diseases", {"disease_ids": [body.disease_id]})
    selected = next((profile for profile in profiles if profile.get("disease_id") == body.disease_id), None)
    if selected is None:
        raise ValueError("Bệnh đã chọn không còn trong đồ thị tri thức. Vui lòng dự đoán lại.")
    name = selected["name"]
    chunks = await asyncio.gather(
        knowledge.search_semantic(name, 4), knowledge.search_semantic(f"{name} điều trị tiên lượng phòng bệnh", 4)
    )
    sources = number_sources(list(chunks))
    # ...
    record = keep_record_cites(result, {s["id"] for s in sources})
    # Bác sĩ chọn bệnh nào thì báo cáo luôn giữ bệnh đó, kể cả khi LLM trả tên khác.
    record.definitive_diagnosis = f"{name} (nhận định sơ bộ, bác sĩ cần xác nhận)"
