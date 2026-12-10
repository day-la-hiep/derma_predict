import asyncio
import json

from langchain_core.messages import HumanMessage, SystemMessage

from app.clients import KnowledgeClient
from app.common.evidence import get_cited_ids, keep_known_cites, number_sources
from app.common.llm import get_model
from app.dto.diagnosis import DiagnosisReportInput
from app.dto.medical_record import MedicalRecord
from app.prompt.prediction_prompt import DISCLAIMER
from app.prompt.report_prompt import REPORT_SYSTEM
from app.tools.hybrid_retrieval.fusion import book_result
from app.tools.hybrid_retrieval.pipeline import run_hybrid


async def generate_diagnosis_report(body: DiagnosisReportInput, knowledge: KnowledgeClient) -> dict:
    # Tên bệnh lấy lại từ graph, không dùng tên tự do của client để viết kết luận.
    profiles = await knowledge._post("/internal/graph/expand-diseases", {"disease_ids": [body.disease_id]})
    selected = next((profile for profile in profiles if profile.get("disease_id") == body.disease_id), None)
    if selected is None:
        raise ValueError("Bệnh đã chọn không còn trong đồ thị tri thức. Vui lòng dự đoán lại.")
    name = selected["name"]
    found = await asyncio.gather(run_hybrid(name), run_hybrid(f"{name} điều trị tiên lượng phòng bệnh"))
    # đoạn graph đã gắn sẵn với bệnh (điều trị, chăm sóc, phân biệt, xét nghiệm): bù chỗ câu tra không trúng
    graph_chunks = await knowledge.get_disease_sources(body.disease_id)
    sources = number_sources([*(chunks[:4] for chunks in found), [book_result(chunk) for chunk in graph_chunks]])
    result = (
        await get_model()
        .with_structured_output(MedicalRecord, method="function_calling")
        .ainvoke(
            [
                SystemMessage(content=(REPORT_SYSTEM)),
                HumanMessage(
                    content=json.dumps(
                        {"form": body.form.model_dump(), "selected_disease": selected, "sources": sources,
                         "doctor_instructions": body.doctor_instructions.strip()},
                        ensure_ascii=False,
                    )
                ),
            ]
        )
    )
    if not isinstance(result, MedicalRecord):
        raise RuntimeError("Model chưa tạo được báo cáo theo mẫu.")
    record = keep_record_cites(result, {s["id"] for s in sources})
    # Bác sĩ chọn bệnh nào thì báo cáo luôn giữ bệnh đó, kể cả khi LLM trả tên khác.
    record.definitive_diagnosis = f"{name} (nhận định sơ bộ, bác sĩ cần xác nhận)"
    cited = get_cited_ids(json.dumps(record.model_dump(), ensure_ascii=False))
    return {
        "disease_id": body.disease_id,
        "diagnosis": name,
        "record": record.model_dump(),
        "sources": [s for s in sources if s["id"] in cited],
        "disclaimer": DISCLAIMER,
    }


def keep_record_cites(record: MedicalRecord, ids: set[str]) -> MedicalRecord:
    data = record.model_dump()
    for key, value in data.items():
        if isinstance(value, str):
            data[key] = keep_known_cites(value, ids)
        else:
            data[key] = [keep_known_cites(item, ids) for item in value]
    return MedicalRecord.model_validate(data)
