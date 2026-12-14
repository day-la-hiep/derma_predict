# sinh bản nháp báo cáo cho bệnh bác sĩ đã chọn
async def generate_diagnosis_report(body: DiagnosisReportInput, knowledge: KnowledgeClient) -> dict:
    # lấy tên bệnh từ đồ thị thay vì tên client gửi lên
    profiles = await knowledge._post("/internal/graph/expand-diseases", {"disease_ids": [body.disease_id]})
    selected = next((profile for profile in profiles if profile.get("disease_id") == body.disease_id), None)
    if selected is None:
        raise ValueError("Bệnh đã chọn không còn trong đồ thị tri thức. Vui lòng dự đoán lại.")
    name = selected["name"]
    found = await asyncio.gather(run_hybrid(name), run_hybrid(f"{name} điều trị tiên lượng phòng bệnh"))
    # thêm các đoạn đã gắn sẵn với bệnh trên đồ thị, phòng khi tìm kiếm không trúng
    graph_chunks = await knowledge.get_disease_sources(body.disease_id)
    sources = number_sources([*(chunks[:4] for chunks in found), [book_result(chunk) for chunk in graph_chunks]])
    # ...
    record = keep_record_cites(result, {s["id"] for s in sources})
    # luôn giữ bệnh bác sĩ đã chọn, kể cả khi LLM trả tên khác
    record.definitive_diagnosis = f"{name} (nhận định sơ bộ, bác sĩ cần xác nhận)"
