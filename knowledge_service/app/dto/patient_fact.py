from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

FactRole = Literal["LESION", "COLOR", "SITE", "CONFIGURATION", "DISTRIBUTION", "WITH_SYMPTOM", "DRUG", "HISTORY", "EXPOSURE", "TRIGGER", "COURSE",
                   "SYSTEMIC_FINDING", "CLINICAL_SIGN", "AGE_GROUP", "DIAGNOSIS"]


class OnsetInput(BaseModel):
    """Khởi phát đã chuẩn hoá từ lời kể ("rát từ sáng" = 0 day morning); knowledge tự tính mốc từ thời điểm ghi nhận."""

    ago: int = Field(default=0, ge=0, le=1000)  # số đơn vị tính lùi, 0 = hôm nay / giờ này
    unit: Literal["hour", "day", "week", "month", "year"] = "day"
    part: Literal["morning", "noon", "afternoon", "evening", "night"] | None = None
    phrase: str = Field(default="", max_length=60)  # cụm nguyên văn ("2 ngày nay"): đọc được bằng quy tắc thì thắng ago/unit


class PatientFactInput(BaseModel):
    role: FactRole
    label: str = Field(min_length=1)  # lời người bệnh
    # ID gợi ý phải tồn tại với nhãn phù hợp trong graph.
    graph_id: str | None = None
    text_en: str = ""
    detail: str = ""  # chi tiết chữ tự do (mức độ, thời điểm trong ngày...), không phải khoá
    present: bool = True  # false = người bệnh nói không có ("không ngứa")
    drug_kind: Literal["taking", "allergy"] = "taking"  # role DRUG
    of: Literal["self", "family"] = "self"  # role HISTORY
    effect: Literal["trigger", "aggravate", "relieve"] = "trigger"  # role TRIGGER
    lesion_id: str | None = None  # id có sẵn, hoặc id mới do agent tự sinh (chưa có thì tạo, thuộc bệnh nhân này)
    # tổn thương cũ mà `lesion_id` là trạng thái biến đổi của nó (mụn nước -> vảy tiết): ghi cạnh EVOLVES_TO cũ -> mới
    evolves_from: str | None = None
    scope: str = "skin"  # skin | mucosa | nail | hair | organ; `body` = thuộc người bệnh, không gắn tổn thương (sốt)
    onset_text: str = ""
    onset: OnsetInput | None = None  # ưu tiên hơn onset_text khi có
    source_message_id: str | None = None
    observed_at: datetime | None = None
    origin: Literal["text", "image"] = "text"  # image = model ảnh nhìn thấy, không phải người bệnh kể


class PatientFactsApplyInput(BaseModel):
    patient_id: str = Field(min_length=1)
    facts: list[PatientFactInput]


class SkippedFact(BaseModel):
    index: int
    reason: str


class PatientFactsApplyOutput(BaseModel):
    applied: int
    unmapped: int = 0
    skipped: list[SkippedFact]


class PatientLesionOutput(BaseModel):
    id: str
    site_text: str  # chữ của cạnh SITE hiện hành
    site_graph_id: str | None = None  # node BodySite của cạnh SITE
    # chính vị trí đó cùng vị trí cha và con theo PART_OF của graph (không gồm vị trí anh em): AI nối tổn thương mới vào tổn thương này
    site_related_graph_ids: list[str] = []


class PatientFactOutput(BaseModel):
    id: str = ""  # id ổn định của cạnh: form chốt của bác sĩ trỏ tới fact nguồn bằng id này
    fact_type: str = "other"  # symptom | lesion | history | medication | allergy | other (cho UI và snapshot)
    lesion_id: str | None
    role: str
    relation: str
    category: int | None = None  # nhóm khám cũ suy từ vai trò, để clinical giữ cách hiển thị
    label: str  # lời người bệnh
    graph_id: str | None = None
    graph_name: str = ""  # tên node graph khi đã chuẩn hoá
    detail: str = ""
    present: bool | None
    status: str
    kind: str = ""  # thuốc: taking | allergy
    of: str = ""
    onset_text: str = ""
    onset_at: str | None = None  # ngày "2026-11-26" hoặc thời điểm "2026-11-28T06:00+07:00" tuỳ onset_precision
    onset_precision: str | None = None  # day | part (buổi) | hour
    observed_at: str | None = None
    last_confirmed_at: str | None = None
    stale: bool
    source_message_id: str | None = None
    origin: str = "text"  # image khi mọi lần ghi nhận đều từ ảnh; người bệnh kể lại thì thành text


class PatientFactsOutput(BaseModel):
    lesions: list[PatientLesionOutput]
    facts: list[PatientFactOutput]
    unmapped: list[PatientFactOutput] = Field(default_factory=list)


class ProfileFactItem(BaseModel):
    fact_type: str = Field(pattern="^(allergy|history|medication)$")
    label: str = Field(min_length=1, max_length=255)
    detail: str = Field(default="", max_length=300)


class ProfileFactsReplaceInput(BaseModel):
    facts: list[ProfileFactItem] = Field(default_factory=list)
