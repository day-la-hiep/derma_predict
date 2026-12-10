"""Hợp đồng đầu vào và schema trích xuất graph chuẩn."""
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SCHEMA_VERSION = "derma-graph-2"
PATTERNS = {
    "Presentation", "Context", "TriggerPattern", "TestInterpretation",
    "Treatment", "CareAdvice",
}
ATOM_TYPES = {
    "Disease", "AgeGroup", "Sex", "SkinType", "PhysiologicState", "Symptom", "Course",
    "Exposure", "Allergen", "Drug", "Lesion", "Descriptor",
    "BodySite", "ClinicalSign", "SystemicFinding", "Test", "TestFinding", "Pathogen",
}
HIERARCHY_TYPES = {"Disease", "Lesion", "Symptom", "ClinicalSign", "SystemicFinding", "Presentation"}
RELATIONS = {
    "IS_A": (HIERARCHY_TYPES, HIERARCHY_TYPES),
    "PART_OF": ({"BodySite"}, {"BodySite"}),
    "HAS_PRESENTATION": ({"Disease"}, {"Presentation"}),
    "LESION": ({"Presentation"}, {"Lesion"}),
    # v2: màu, hình dạng, phân bố, bề mặt, bờ… gộp vào DESCRIPTOR; loại đặc điểm là `aspect` trên value
    "DESCRIPTOR": ({"Presentation"}, {"Descriptor"}),
    "SITE": ({"Presentation"}, {"BodySite"}),
    "WITH_SYMPTOM": ({"Presentation"}, {"Symptom"}),
    # câu "Vị trí hay gặp: …" không chỉ đích danh tổn thương nào: vị trí của bệnh, không gắn vào Presentation
    "HAS_SITE": ({"Disease"}, {"BodySite"}),
    "HAS_CLINICAL_SIGN": ({"Disease"}, {"ClinicalSign"}),
    "HAS_SYSTEMIC_FINDING": ({"Disease"}, {"SystemicFinding"}),
    "CAUSED_BY": ({"Disease"}, {"Pathogen"}),
    "IN_CONTEXT": (PATTERNS - {"Context"}, {"Context"}),
    "EXPOSURE": ({"TriggerPattern"}, {"Drug", "Exposure", "Allergen"}),
    "RESULTS_IN": ({"TriggerPattern"}, {"Presentation", "SystemicFinding"}),
    "CHARACTERIZES": ({"TriggerPattern"}, {"Disease"}),
    "OF_TEST": ({"TestInterpretation"}, {"Test"}),
    "INDICATES": ({"TestInterpretation"}, {"Disease"}),
    # câu chỉ định xét nghiệm ("nên làm", "không khuyến cáo"): không có kết quả nên không qua TestInterpretation
    "WORKUP": ({"Disease"}, {"Test"}),
    "PRECURSOR_OF": ({"Disease"}, {"Disease"}),
    # bệnh chủ thể → bệnh sách bảo cần chẩn đoán phân biệt; chỉ để tra cứu, so khớp không cộng điểm
    "DIFFERENTIAL_OF": ({"Disease"}, {"Disease"}),
    # hướng dẫn điều trị và chăm sóc trong sách: chỉ để tra cứu / giải thích, không dùng khi so khớp chẩn đoán
    "TREATS": ({"Treatment"}, {"Disease"}),
    "USES": ({"Treatment"}, {"Drug"}),
    "ADVISED_FOR": ({"CareAdvice"}, {"Disease"}),
}
SAME_TYPE_RELATIONS = {"IS_A", "PART_OF"}
ACYCLIC_RELATIONS = SAME_TYPE_RELATIONS
CORE_ATOM_TYPES = {
    "Disease", "Symptom", "Drug", "Exposure", "Allergen", "Lesion", "Descriptor",
    "BodySite", "ClinicalSign", "SystemicFinding", "Test", "Pathogen",
}
CORE_TYPES = CORE_ATOM_TYPES | PATTERNS
CORE_RELATION_NAMES = {
    "IS_A", "PART_OF", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING", "CAUSED_BY",
    "HAS_PRESENTATION", "LESION", "DESCRIPTOR", "SITE", "WITH_SYMPTOM", "HAS_SITE",
    "IN_CONTEXT",
    "EXPOSURE", "RESULTS_IN", "CHARACTERIZES", "OF_TEST", "INDICATES", "WORKUP",
    "PRECURSOR_OF", "DIFFERENTIAL_OF", "TREATS", "USES", "ADVISED_FOR",
}
CORE_RELATIONS = {
    rel: (RELATIONS[rel][0] & CORE_TYPES, RELATIONS[rel][1] & CORE_TYPES) for rel in CORE_RELATION_NAMES
}
# Phân cấp bệnh chỉ lấy từ bảng bệnh chuẩn: LLM đọc "liên quan / phối hợp với" thành IS_A (viêm da cơ địa → vảy nến)
LLM_RELATIONS = {rel: ends for rel, ends in CORE_RELATIONS.items() if rel != "IS_A"}
# LLM vẫn trả Treatment + USES; lúc dựng graph phác đồ một thuốc gộp thành cạnh thuốc → bệnh (consolidate.collapse_treatments)
CORE_RELATIONS["TREATS"] = ({"Treatment", "Drug"}, {"Disease"})
NODE_FIELDS = {
    "Presentation": {"severity", "size", "number"},
    "Context": {"stage", "variant", "age_group", "skin_type", "state"},
    "TriggerPattern": {"effect", "latency_min", "latency_max", "unit"},
    "TestInterpretation": {"when", "result"},
    # line: đầu tay / thay thế / phối hợp; method: điều trị không dùng thuốc (chiếu đèn, phẫu thuật, đốt điện…)
    "Treatment": {"line", "route", "dose", "frequency", "duration", "method", "note"},
    # action: do (nên làm) / avoid (tránh); topic: vệ sinh, dinh dưỡng, tránh nắng, sinh hoạt, theo dõi, tái khám, phòng lây
    "CareAdvice": {"text", "action", "topic"},
}
EDGE_FIELDS = {
    "IS_A": {"relation"},
    "HAS_PRESENTATION": {"freq", "characteristic", "polarity", "group"},
    "HAS_CLINICAL_SIGN": {"freq", "polarity"},
    "HAS_SYSTEMIC_FINDING": {"freq", "polarity"},
    "HAS_SITE": {"freq", "polarity"},
    "SITE": {"laterality", "polarity"},
    "LESION": {"polarity"}, "WITH_SYMPTOM": {"polarity"},
    # `lesion`: đặc điểm thuộc LESION nào khi biểu hiện có nhiều LESION ("màng đỏ" + "vảy tiết vàng")
    "DESCRIPTOR": {"polarity", "lesion"},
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



class PresentationPart(StrictModel):
    relation: Literal["LESION", "DESCRIPTOR", "SITE", "WITH_SYMPTOM"]
    term: str = Field(min_length=1)
    term_en: str = ""
    # phủ định của riêng part ("loét không đau"), khác polarity của cả biểu hiện ("không có loét")
    polarity: Literal["present", "absent"] = "present"
    lesion: str = ""
    properties: Properties = Field(default_factory=dict)


class PresentationDraft(StrictModel):
    quote: str = Field(min_length=8)
    # LLM hay bỏ trống polarity ở câu khẳng định; chỉ câu phủ định mới cần ghi "absent"
    polarity: Literal["present", "absent"] = "present"
    freq: str = ""
    properties: Properties = Field(default_factory=dict)
    parts: list[PresentationPart] = Field(min_length=1)

    def as_graph(self, disease_id: str) -> Draft:
        nodes = [
            Node(ref="disease", kind="Disease", term=disease_id),
            Node(ref="presentation", kind="Presentation", properties=self.properties),
        ]
        edges = [
            Edge(source="disease", relation="HAS_PRESENTATION", target="presentation",
                 properties={"polarity": self.polarity, **({"freq": self.freq} if self.freq else {})}),
        ]
        for i, part in enumerate(self.parts):
            ref = f"part-{i}"
            nodes.append(Node(ref=ref, kind=next(iter(RELATIONS[part.relation][1])), term=part.term, term_en=part.term_en))
            # chỉ ghi khi phủ định để ID biểu hiện khẳng định không đổi
            properties = {**part.properties, "polarity": "absent"} if part.polarity == "absent" else dict(part.properties)
            if part.relation == "DESCRIPTOR" and part.lesion:
                properties["lesion"] = part.lesion
            edges.append(Edge(source="presentation", relation=part.relation, target=ref, properties=properties))
        return Draft(quote=self.quote, nodes=nodes, edges=edges)

