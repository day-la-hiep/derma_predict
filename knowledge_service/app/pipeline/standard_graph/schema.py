"""Hợp đồng đầu vào và schema trích xuất graph chuẩn."""
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SCHEMA_VERSION = "derma-graph-3"
# DiseaseLesion: một cặp (bệnh, loại tổn thương), gom mọi câu tả tổn thương đó của bệnh
PATTERNS = {"DiseaseLesion", "TestInterpretation", "CareAdvice"}
ATOM_TYPES = {"Disease", "Lesion", "Descriptor", "BodySite", "Symptom", "Exposure", "Drug", "Test", "Pathogen"}
HIERARCHY_TYPES = {"Disease", "Lesion", "Descriptor", "Symptom"}
RELATIONS = {
    "IS_A": (HIERARCHY_TYPES, HIERARCHY_TYPES),
    "PART_OF": ({"BodySite"}, {"BodySite"}),
    "HAS_LESION": ({"Disease"}, {"DiseaseLesion"}),
    "OF_TYPE": ({"DiseaseLesion"}, {"Lesion"}),
    # đặc điểm của một tổn thương; aspect "phân bố" hoặc câu không nhắc tổn thương nào thì gắn thẳng vào bệnh
    "HAS_DESCRIPTOR": ({"Disease", "DiseaseLesion"}, {"Descriptor"}),
    # vị trí treo ở bệnh, không gắn từng tổn thương
    "HAS_SITE": ({"Disease"}, {"BodySite"}),
    # mọi biểu hiện không nhìn thấy trên da: cảm giác người bệnh kể, toàn thân, dấu hiệu khám có tên
    "HAS_SYMPTOM": ({"Disease"}, {"Symptom"}),
    "TRIGGERED_BY": ({"Disease"}, {"Exposure", "Drug"}),
    "CAUSED_BY": ({"Disease"}, {"Pathogen"}),
    # tra cứu, không cộng điểm khi chẩn đoán
    "DIFFERENTIAL_OF": ({"Disease"}, {"Disease"}),
    "TREATS": ({"Drug"}, {"Disease"}),
    "WORKUP": ({"Disease"}, {"Test"}),
    "OF_TEST": ({"TestInterpretation"}, {"Test"}),
    "INDICATES": ({"TestInterpretation"}, {"Disease"}),
    "ADVISED_FOR": ({"CareAdvice"}, {"Disease"}),
}
SAME_TYPE_RELATIONS = {"IS_A", "PART_OF"}
ACYCLIC_RELATIONS = SAME_TYPE_RELATIONS
CORE_ATOM_TYPES = ATOM_TYPES
CORE_TYPES = ATOM_TYPES | PATTERNS
CORE_RELATIONS = RELATIONS
# Phân cấp lấy từ bảng bệnh chuẩn và bộ thuật ngữ, không trích từ sách
LLM_RELATIONS = {rel: ends for rel, ends in RELATIONS.items() if rel not in SAME_TYPE_RELATIONS}
MUC_DO = ("đặc trưng", "thường gặp", "có thể gặp")
TRIGGER_EFFECTS = ("khởi phát", "nặng thêm", "làm đỡ")
NODE_FIELDS = {
    "DiseaseLesion": set(),
    "TestInterpretation": {"when", "result"},
    # action: do (nên làm) / avoid (tránh); topic: vệ sinh, dinh dưỡng, tránh nắng, sinh hoạt, theo dõi, tái khám, phòng lây
    "CareAdvice": {"text", "action", "topic"},
}
EDGE_FIELDS = {
    "IS_A": {"relation"},
    "HAS_LESION": {"polarity", "muc_do"},
    "HAS_DESCRIPTOR": {"polarity", "muc_do"},
    "HAS_SITE": {"polarity", "muc_do"},
    "HAS_SYMPTOM": {"polarity", "muc_do"},
    "TRIGGERED_BY": {"effect"},
    "INDICATES": {"polarity", "strength"},
    # recommend: do (nên làm) / avoid (không khuyến cáo); when: hoàn cảnh làm; purpose: mục đích
    "WORKUP": {"recommend", "when", "purpose"},
    # feature: điểm phân biệt hai bệnh theo chữ sách
    "DIFFERENTIAL_OF": {"feature"},
    # indicated: sách chỉ định; contraindicated: sách nói không dùng / chống chỉ định cho bệnh này
    "TREATS": {"polarity"},
}
Scalar = str | int | float | bool


def _omit_null_properties(value: object) -> object:
    return {k: v for k, v in value.items() if v is not None} if isinstance(value, dict) else value


Properties = Annotated[dict[str, Scalar], BeforeValidator(_omit_null_properties)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Scope(StrictModel):
    version: str = Field(min_length=1)
    disease_ids: list[str] = Field(min_length=1)


class Evidence(StrictModel):
    # căn cứ cho một trường của value: nguồn chuẩn trong Reference, hoặc expert_review khi người duyệt tự quyết (không có nguồn chuẩn)
    field: Literal["label_vi", "label_en", "definition_vi", "definition_en", "alignment"]
    source: str = Field(min_length=1)  # SNOMED_VN, HPO, UBERON, ILDS, DrugBank, expert_review
    ref: str | None = None  # id dòng Reference, vd SNOMEDCT:25694009
    locator: dict[str, str | int] = Field(default_factory=dict)  # trang / bảng để mở bản gốc (ILDS không chép định nghĩa)


class ValueDefinition(StrictModel):
    text: str = Field(min_length=1, max_length=4000)
    language: Literal["vi", "en"] = "vi"
    document_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    page: int = Field(ge=1)
    quote: str = Field(min_length=8, max_length=8000)


class Term(StrictModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, allow_inf_nan=False)  # bộ cũ còn trường `organ` đã bỏ

    id: str = Field(min_length=1)
    kind: str
    name_vi: str = Field(min_length=1)
    name_en: str = ""  # bộ lập từ giáo trình tiếng Việt không có tên tiếng Anh
    synonyms: list[str] = Field(default_factory=list)
    source: str = Field(min_length=1)
    # Nhãn đã tra trong nguồn chuẩn ({"HPO": "Papule"}) và mã tìm được; build_graph_values điền, loader ghi lên node
    match: dict[str, str] = Field(default_factory=dict)
    standard_ids: list[str] = Field(default_factory=list)
    parent: str | None = None
    aspect: str | None = None  # chỉ Descriptor: màu, hình dạng, phân bố, bề mặt, bờ…
    definition_en: str | None = None
    definition_vi: str | None = None
    definitions: list[ValueDefinition] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class DiseaseValue(StrictModel):
    id: str
    name_vi: str
    name_en: str = ""
    disease_kind: str
    source: str = ""  # các giáo trình có tri thức trích cho bệnh này
    synonyms: list[str] = Field(default_factory=list)
    standard_ids: list[str] = Field(default_factory=list)
    icd10_source: str | None = None
    icd10_match: Literal["equivalent"] | None = None
    parent: str | None = None


class Vocabulary(StrictModel):
    version: str = Field(min_length=1)
    sources: dict[str, dict[str, str | int]] = Field(default_factory=dict)
    terms: list[Term] = Field(default_factory=list)  # v2: bản đầu rỗng, value có dần qua Reconciliation
    # graph-values.json (đầu ra build_graph_values) kèm bệnh trong scope; file từ vựng thử nghiệm thì để trống
    diseases: list[DiseaseValue] = Field(default_factory=list)


class Chunk(StrictModel):
    id: str
    section_id: str
    title: str
    disease_id: str
    page: int
    original_page: int
    text: str


class Node(StrictModel):
    ref: str = Field(min_length=1)
    kind: str
    term: str = Field(default="", description="ID hoặc nhãn nguyên tử để đối chiếu vocabulary")
    # Tên y khoa tiếng Anh LLM ghi khi term ngoài vocabulary; dùng để đề xuất value, không dùng khi đối chiếu
    term_en: str = ""
    properties: Properties = Field(default_factory=dict)


class Edge(StrictModel):
    source: str
    relation: str
    target: str
    properties: Properties = Field(default_factory=dict)


class Draft(StrictModel):
    quote: str = Field(min_length=8)
    nodes: list[Node] = Field(min_length=2)
    edges: list[Edge] = Field(min_length=1)


class ManifestationPart(StrictModel):
    relation: Literal["LESION", "DESCRIPTOR", "SITE", "SYMPTOM"]
    term: str = Field(min_length=1)
    term_en: str = ""
    # phủ định của riêng part ("loét không đau"), khác polarity của cả câu ("không có loét")
    polarity: Literal["present", "absent"] = "present"
    lesion: str = ""


class ManifestationDraft(StrictModel):
    quote: str = Field(min_length=8)
    # LLM hay bỏ trống polarity ở câu khẳng định; chỉ câu phủ định mới cần ghi "absent"
    polarity: Literal["present", "absent"] = "present"
    muc_do: Literal["", "đặc trưng", "thường gặp", "có thể gặp"] = ""
    parts: list[ManifestationPart] = Field(min_length=1)
