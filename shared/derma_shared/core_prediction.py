from typing import Literal

from pydantic import BaseModel, Field

# Vai trò của dữ kiện người bệnh: quyết định tra chữ theo nhãn node nào (`core_prediction_service._ROLE_LABELS`).
# So khớp dùng id node nên vai trò không giới hạn dữ kiện khớp được đường đi nào.
PresentationRole = Literal[
    "LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM",
    "FEATURE", "COURSE", "DRUG", "EXPOSURE", "HISTORY", "PATHOGEN", "TEST_FINDING", "CONTEXT",
]
# Đường đi từ node giá trị tới bệnh trong graph (`core_prediction_service._PATHS`)
GraphPath = Literal[
    "presentation", "site", "symptom", "descriptor", "pathogen", "trigger",
]


class PatientComponent(BaseModel):
    fact_id: str
    role: PresentationRole
    text: str = Field(min_length=1, max_length=120)
    present: bool
    source_ref: str
    source: Literal["text", "image"] = "text"
    # Node giá trị graph đã chuẩn hoá ở intake (`resolve-values`); có thì so khớp dùng thẳng, không tra chữ lại.
    graph_id: str | None = None


class PatientPresentation(BaseModel):
    presentation_id: str
    components: list[PatientComponent] = Field(min_length=1)


class ValueQuery(BaseModel):
    role: PresentationRole
    text: str = Field(min_length=1, max_length=120)


class ResolveValuesInput(BaseModel):
    items: list[ValueQuery] = Field(max_length=50)


class ResolvedValue(BaseModel):
    role: PresentationRole
    text: str
    # None = chữ không có trong bộ từ vựng của vai trò này, hoặc khớp nhiều node (không đoán).
    graph_id: str | None = None
    name: str | None = None


class ResolvedValues(BaseModel):
    items: list[ResolvedValue]


class PatientTestResult(BaseModel):
    source_ref: str
    test_id: str
    result: str


class CorePredictionInput(BaseModel):
    tests: list[PatientTestResult] = Field(default_factory=list)
    presentations: list[PatientPresentation]
    # bỏ trống thì dùng ngưỡng của luồng bác sĩ; luồng bệnh nhân hạ xuống vì lời mô tả thường ít có dấu hiệu hiếm
    min_specificity: float | None = Field(default=None, ge=0)
    # dữ kiện không thuộc nhóm tổn thương nào (triệu chứng chung, thuốc, bệnh đã mắc, thời gian): khớp mọi đường đi trừ việc ghép mẫu
    findings: list[PatientComponent] = Field(default_factory=lambda: list[PatientComponent]())


class BookEvidence(BaseModel):
    id: str
    document_id: str
    title: str
    section_title: str | None = None
    original_page: int
    quote: str


class MatchedComponent(PatientComponent):
    """Thành phần đã khớp: Knowledge luôn điền `graph_id` bằng node graph của mẫu, kể cả khi intake chưa chuẩn hoá được."""


class PresentationMatch(BaseModel):
    patient_presentation_id: str
    graph_presentation_id: str
    graph_presentation_name: str
    coverage: Literal["complete", "partial"]
    missing: list[str]
    contradicted: list[str] = Field(default_factory=list)
    contextual: bool
    matched: list[MatchedComponent]
    evidence: BookEvidence


class GraphMatch(MatchedComponent):
    """Một dữ kiện người bệnh gặp một node giá trị trên một đường đi tới bệnh."""

    path: GraphPath
    relation: str
    graph_name: str
    # mẫu biểu hiện chứa node (chỉ path="presentation") và nhóm tổn thương của dữ kiện (None = dữ kiện rời)
    graph_presentation_id: str | None = None
    patient_presentation_id: str | None = None
    # False: người bệnh có mà sách nói không có, hoặc ngược lại; không cộng điểm
    agrees: bool = True
    specificity: float
    evidence: BookEvidence | None = None


class TestScore(BaseModel):
    test_id: str
    source_ref: str
    name: str
    result: str
    polarity: Literal["supports", "rules_out"]
    weight: float
    evidence: BookEvidence


class DiseaseCandidate(BaseModel):
    test_scores: list[TestScore] = Field(default_factory=list)
    disease_id: str
    name: str
    score: float
    matches: list[GraphMatch]
    # câu sách dẫn chính: của mẫu khớp tốt nhất, không có mẫu thì của dữ kiện đặc hiệu nhất
    evidence: BookEvidence
    # mẫu biểu hiện khớp tốt nhất với một nhóm tổn thương; None khi bệnh chỉ khớp qua đường đi khác
    match: PresentationMatch | None = None
    # nhóm / bệnh cha theo IS_A trong graph: nhãn CNN thường là nhóm nên so với cả các mã này
    ancestor_ids: list[str] = Field(default_factory=lambda: list[str]())


class CorePrediction(BaseModel):
    warnings: list[str] = Field(default_factory=list)
    candidates: list[DiseaseCandidate]


class ExpandDiseasesInput(BaseModel):
    disease_ids: list[str] = Field(min_length=1, max_length=5)


class GraphComponent(BaseModel):
    role: PresentationRole
    graph_id: str
    name: str


class GraphPresentationProfile(BaseModel):
    presentation_id: str
    name: str
    contextual: bool
    components: list[GraphComponent]
    evidence: list[BookEvidence]


class GraphDiseaseProfile(BaseModel):
    disease_id: str
    name: str
    presentations: list[GraphPresentationProfile]
