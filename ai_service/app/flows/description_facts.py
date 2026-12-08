import logging
from typing import Any, Literal

from derma_shared.errors import AppError
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.common.llm import get_model
from app.dto.description_facts import Speaker

logger = logging.getLogger(__name__)

MAX_FACTS = 30
DETAIL_MAX_CHARS = 300

_MAX_ATTEMPTS = 2

FactType = Literal["symptom", "lesion", "history", "medication", "allergy", "other"]

DESCRIPTION_SYSTEM = """Bạn là bộ phận chuyển MÔ TẢ CỦA BÁC SĨ thành DỮ KIỆN LÂM SÀNG nội bộ của hệ thống da liễu. Người dùng không đọc đầu ra này: chỉ gọi hàm, KHÔNG chào hỏi, KHÔNG viết văn bản.

Đầu vào là đoạn bác sĩ tự mô tả sau khi khám trực tiếp. Nêu các dữ kiện bác sĩ ghi nhận mà CHƯA có trong "Dữ kiện đã biết".
* Chỉ ghi điều bác sĩ khám thấy hoặc hỏi được: tổn thương (vị trí, hình thái, kích thước, màu, phân bố) là lesion; triệu chứng cơ năng là symptom; tiền sử / bệnh nền / yếu tố tiếp xúc là history; thuốc đang dùng là medication; dị ứng là allergy.
* Tuyệt đối KHÔNG suy diễn chẩn đoán, KHÔNG thêm dữ kiện, mức độ hay con số mà bác sĩ không viết. Kết luận bệnh KHÔNG phải là dữ kiện.
* Nhãn ngắn (tối đa 8 từ). `detail` giữ đúng lời bác sĩ, không diễn giải thêm.
* `site_text` và `onset_text` CHỈ điền khi bác sĩ viết rõ vị trí / thời điểm khởi phát của dữ kiện đó; không suy ra, không tự tính ngày; không viết thì để trống.
* Dữ kiện đã biết mà mô tả không đổi thì KHÔNG nhắc lại. Cùng ý với một dữ kiện đã biết nhưng mô tả có chi tiết khác thì dùng lại ĐÚNG NGUYÊN VĂN nhãn đã biết và `detail` là giá trị đầy đủ mới.
* Mô tả không có dữ kiện lâm sàng nào thì trả danh sách rỗng."""

# Mô tả bệnh nhân viết lúc đặt lịch: tóm thành dữ kiện cho bác sĩ đọc trước khi khám.
PATIENT_DESCRIPTION_SYSTEM = """Bạn là bộ phận chuyển MÔ TẢ BỆNH NHÂN TỰ VIẾT KHI ĐẶT LỊCH KHÁM thành DỮ KIỆN LÂM SÀNG cho bác sĩ da liễu đọc trước buổi khám. Người dùng không đọc đầu ra này: chỉ gọi hàm, KHÔNG chào hỏi, KHÔNG viết văn bản.

* Chỉ ghi điều bệnh nhân kể có liên quan đến bệnh: tổn thương (vị trí, hình thái, kích thước, màu, phân bố) là lesion; triệu chứng cơ năng (ngứa, đau, rát...) là symptom; tiền sử / bệnh nền / yếu tố tiếp xúc là history; thuốc đang dùng là medication; dị ứng là allergy. Bỏ qua lời chào, lịch rảnh, câu hỏi hành chính.
* Tuyệt đối KHÔNG suy diễn chẩn đoán, KHÔNG thêm dữ kiện, mức độ hay con số mà bệnh nhân không viết. Bệnh nhân tự đoán tên bệnh thì ghi là history với `detail` nguyên văn ("bệnh nhân nghĩ là ..."), không coi là kết luận.
* Nhãn ngắn (tối đa 8 từ). `detail` giữ đúng lời bệnh nhân, không diễn giải thêm.
* `site_text` và `onset_text` CHỈ điền khi bệnh nhân viết rõ vị trí / thời điểm khởi phát của dữ kiện đó; không suy ra, không tự tính ngày.
* Mô tả không có dữ kiện lâm sàng nào thì trả danh sách rỗng."""


class DescribedFact(BaseModel):
    template_label: str = Field(description="Tên chuẩn ngắn của dữ kiện (tối đa 8 từ)")
    fact_type: FactType
    detail: str = Field(description="Đúng lời người mô tả về dữ kiện này (tối đa 25 từ)")
    site_text: str = Field(
        default="", description="Vị trí trên cơ thể đúng lời người mô tả; để trống nếu không nêu vị trí cho dữ kiện này"
    )
    onset_text: str = Field(
        default="", description="Cụm thời gian khởi phát đúng lời người mô tả; để trống nếu không nêu"
    )


class DescribedFacts(BaseModel):
    """Bản ghi NỘI BỘ của hệ thống, người dùng không đọc: chỉ điền các trường, không chào hỏi."""

    facts: list[DescribedFact] = Field(default_factory=list)


def render_known_facts(facts: list[dict[str, Any]]) -> str:
    lines = [f"- [{fact['fact_type']}] {fact['template_label']}: {fact['detail']}" for fact in facts]
    return "\n".join(lines) or "(chưa có)"


class DescriptionExtractionError(AppError):
    """Model không trả kết quả hợp lệ: clinical phải báo lỗi chứ không được chốt thiếu dữ kiện."""

    status_code = 502


def get_fact_key(fact_type: str, label: str) -> tuple[str, str]:
    return fact_type, " ".join(label.lower().split())


async def extract_facts_from_description(
    description: str, known: list[dict[str, Any]], *, speaker: Speaker = "doctor"
) -> list[dict[str, str]]:
    """Trả [{fact_type, label, detail, site_text, onset_text}] trong mô tả mà `known` (dict có `fact_type`, `template_label`, `detail`) chưa có; lỗi LLM thì ném `DescriptionExtractionError`."""
    text = description.strip()
    if not text:
        return []
    author = "bác sĩ" if speaker == "doctor" else "bệnh nhân"
    messages = [
        SystemMessage(content=DESCRIPTION_SYSTEM if speaker == "doctor" else PATIENT_DESCRIPTION_SYSTEM),
        HumanMessage(
            content=f"Dữ kiện đã biết:\n{render_known_facts(known)}\n\nMô tả của {author}:\n{text}\n\nGọi hàm DescribedFacts."
        ),
    ]
    structured = get_model().with_structured_output(DescribedFacts, method="function_calling")
    for attempt in range(_MAX_ATTEMPTS):
        try:
            result = await structured.ainvoke(messages)
        except Exception as exc:  # noqa: BLE001  # sai schema / lỗi mạng: thử lại rồi báo lỗi
            logger.warning(
                "lần %d/%d: không trích được dữ kiện từ mô tả của %s: %s", attempt + 1, _MAX_ATTEMPTS, author, exc
            )
            continue
        if not isinstance(result, DescribedFacts):
            logger.warning(
                "lần %d/%d: model không trả DescribedFacts (nhận %s)", attempt + 1, _MAX_ATTEMPTS, type(result).__name__
            )
            continue
        return keep_new_facts(result.facts, known)
    logger.error("không chuyển được mô tả của %s thành dữ kiện sau %d lần thử", author, _MAX_ATTEMPTS)
    raise DescriptionExtractionError("Chưa chuyển được mô tả thành dữ kiện, vui lòng thử lại.")


def keep_new_facts(described: list[DescribedFact], known: list[dict[str, Any]]) -> list[dict[str, str]]:
    known_detail_by_key: dict[tuple[str, str], str] = {}
    for fact in known:
        key = get_fact_key(str(fact.get("fact_type", "")), str(fact.get("template_label", "")))
        known_detail_by_key[key] = str(fact.get("detail", "")).strip()

    # cùng khoá trong một lần trích: bản sau thay bản trước
    new_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for fact in described:
        label = fact.template_label.strip()
        detail = fact.detail.strip()[:DETAIL_MAX_CHARS]
        key = get_fact_key(fact.fact_type, label)
        if not label or known_detail_by_key.get(key) == detail:  # trùng hệt dữ kiện đã biết thì bỏ
            continue
        new_by_key[key] = {
            "fact_type": fact.fact_type,
            "label": label,
            "detail": detail,
            "site_text": fact.site_text.strip(),
            "onset_text": fact.onset_text.strip(),
        }
    return list(new_by_key.values())[:MAX_FACTS]
