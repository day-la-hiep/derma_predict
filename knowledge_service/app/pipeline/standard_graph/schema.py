"""Hợp đồng đầu vào và schema trích xuất graph chuẩn."""
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SCHEMA_VERSION = "derma-graph-2"
PATTERNS = {
    "Presentation", "Context", "CriteriaSet", "Contrast", "TriggerPattern", "TestInterpretation",
}
ATOM_TYPES = {
    "Disease", "AgeGroup", "Sex", "SkinType", "PhysiologicState", "Symptom", "Course",
    "Exposure", "Allergen", "Drug", "Lesion", "Descriptor",
    "BodySite", "ClinicalSign", "SystemicFinding", "Test", "TestFinding", "Pathogen",
    "Mechanism", "BodySystem", "CareLevel", "Advice", "Source",
}
CRITERIA_TARGETS = ATOM_TYPES | {"Presentation", "TriggerPattern", "TestInterpretation"}
CONTEXT_TERMS = {"AgeGroup", "Sex", "SkinType", "PhysiologicState"}
HIERARCHY_TYPES = {"Disease", "Lesion", "Symptom", "ClinicalSign", "SystemicFinding", "Presentation"}
RELATIONS = {
    "IS_A": (HIERARCHY_TYPES, HIERARCHY_TYPES),
    "PART_OF": ({"BodySite", "CriteriaSet"}, {"BodySite", "CriteriaSet"}),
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
    "SECONDARY_TO": ({"Lesion"}, {"Symptom"}),
    "EVOLVES_TO": ({"Presentation"}, {"Presentation"}),
    "PRODUCES": ({"Pathogen"}, {"Presentation"}),
    "IN_CONTEXT": (PATTERNS - {"Context"}, {"Context"}),
    "REQUIRES": ({"CriteriaSet"}, CRITERIA_TARGETS),
    "COUNTS_TOWARD": ({"CriteriaSet"}, CRITERIA_TARGETS),
    "APPLIES_TO": ({"CriteriaSet"}, {"Disease"}),
    "IMPLIES": ({"CriteriaSet"}, {"CareLevel", "Advice"}),
    "BETWEEN": ({"Contrast"}, {"Disease"}),
    "ON_FEATURE": ({"Contrast"}, {"Presentation", "ClinicalSign", "SystemicFinding", "TestInterpretation", "TriggerPattern"}),
    "EXPOSURE": ({"TriggerPattern"}, {"Drug", "Exposure", "Allergen"}),
    "RESULTS_IN": ({"TriggerPattern"}, {"Presentation", "SystemicFinding"}),
    "ACTS_ON": ({"TriggerPattern"}, {"Presentation"}),
    "CHARACTERIZES": ({"TriggerPattern"}, {"Disease"}),
    "OF_TEST": ({"TestInterpretation"}, {"Test"}),
    "FINDING": ({"TestInterpretation"}, {"TestFinding"}),
    "INDICATES": ({"TestInterpretation"}, {"Disease", "Pathogen", "Allergen"}),
    "HAS_COURSE": ({"Disease"}, {"Course"}),
    "HAS_MECHANISM": ({"Disease"}, {"Mechanism"}),
    "MORE_COMMON_IN": ({"Disease"}, CONTEXT_TERMS),
    "COMPLICATION_OF": ({"Disease"}, {"Disease"}),
    "ASSOCIATED_WITH": ({"Disease"}, {"Disease"}),
    "PRECURSOR_OF": ({"Disease"}, {"Disease"}),
    "DEFINED_BY": ({"Context"}, CONTEXT_TERMS),
    "FAVORS": ({"Exposure", "PhysiologicState"}, {"Pathogen"}),
    "ELICITED_ON": ({"ClinicalSign"}, {"Lesion"}),
    "EXAMINES": ({"TestInterpretation"}, {"Presentation"}),
    "CONFIRMED_BY": ({"TriggerPattern"}, {"TestInterpretation"}),
    "ALTERNATIVE_TO": ({"CriteriaSet"}, {"CriteriaSet"}),
    "FROM": (ATOM_TYPES | PATTERNS, {"Source"}),
}
SAME_TYPE_RELATIONS = {"IS_A", "PART_OF"}
ACYCLIC_RELATIONS = SAME_TYPE_RELATIONS | {"EVOLVES_TO"}
CORE_ATOM_TYPES = {
    "Disease", "Symptom", "Drug", "Exposure", "Allergen", "Lesion", "Descriptor",
    "BodySite", "ClinicalSign", "SystemicFinding", "Test", "Pathogen", "CareLevel",
}
CORE_TYPES = CORE_ATOM_TYPES | PATTERNS
CORE_RELATION_NAMES = {
    "IS_A", "PART_OF", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING", "CAUSED_BY", "SECONDARY_TO",
    "HAS_PRESENTATION", "LESION", "DESCRIPTOR", "SITE", "WITH_SYMPTOM", "HAS_SITE",
    "EVOLVES_TO", "PRODUCES", "IN_CONTEXT", "REQUIRES", "COUNTS_TOWARD", "APPLIES_TO", "IMPLIES",
    "BETWEEN", "ON_FEATURE", "EXPOSURE", "RESULTS_IN", "ACTS_ON", "CHARACTERIZES", "OF_TEST", "INDICATES",
    "PRECURSOR_OF", "COMPLICATION_OF",
}
CORE_RELATIONS = {
    rel: (RELATIONS[rel][0] & CORE_TYPES, RELATIONS[rel][1] & CORE_TYPES) for rel in CORE_RELATION_NAMES
}
CORE_RELATIONS["PART_OF"] = ({"BodySite"}, {"BodySite"})
# Phân cấp bệnh chỉ lấy từ bảng bệnh chuẩn: LLM đọc "liên quan / phối hợp với" thành IS_A (viêm da cơ địa → vảy nến)
LLM_RELATIONS = {rel: ends for rel, ends in CORE_RELATIONS.items() if rel != "IS_A"}
NODE_FIELDS = {
    "Presentation": {"severity", "size", "number"},
    "Context": {"stage", "variant", "age_group", "skin_type", "state"},
    "Contrast": {"note_vi", "askable"},
    "TriggerPattern": {"effect", "latency_min", "latency_max", "unit"},
    "TestInterpretation": {"when", "result"},
    "CriteriaSet": {"kind", "rule", "name"},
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
    "BETWEEN": {"value", "detail_vi"},
    "INDICATES": {"polarity", "strength"},
    "EVOLVES_TO": {"interval", "freq"},
    "COUNTS_TOWARD": {"role", "weight"},
    "APPLIES_TO": {"strength"},
    "MORE_COMMON_IN": {"aspect"},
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


class Term(StrictModel):
    id: str = Field(min_length=1)
    kind: str
    name_vi: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    synonyms: list[str] = Field(default_factory=list)
    source: str = Field(min_length=1)
    # Nhãn đã tra trong nguồn chuẩn ({"HPO": "Papule"}) và mã tìm được; build_graph_values điền, loader ghi lên node
    match: dict[str, str] = Field(default_factory=dict)
    standard_ids: list[str] = Field(default_factory=list)
    parent: str | None = None
    aspect: str | None = None  # chỉ Descriptor: màu, hình dạng, phân bố, bề mặt, bờ…
    organ: str | None = None  # chỉ SystemicFinding: thận, tim mạch, phổi… để gom biểu hiện nội tạng theo cơ quan


class DiseaseValue(StrictModel):
    id: str
    name_vi: str
    name_en: str
    disease_kind: str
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

