"""Hợp đồng đầu vào và schema trích xuất graph chuẩn."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

SCHEMA_VERSION = "derma-kb-2"
PATTERNS = {
    "KBPresentation", "KBContext", "KBCriteriaSet", "KBContrast", "KBTriggerPattern", "KBTestInterpretation",
}
ATOM_TYPES = {
    "KBDisease", "KBAgeGroup", "KBSex", "KBSkinType", "KBPhysiologicState", "KBSymptom", "KBCourse",
    "KBExposure", "KBAllergen", "KBDrug", "KBLesion", "KBColor", "KBConfiguration", "KBDistribution",
    "KBBodySite", "KBClinicalSign", "KBSystemicFinding", "KBTest", "KBTestFinding", "KBPathogen",
    "KBMechanism", "KBBodySystem", "KBCareLevel", "KBAdvice", "KBSource",
}
CRITERIA_TARGETS = ATOM_TYPES | {"KBPresentation", "KBTriggerPattern", "KBTestInterpretation"}
CONTEXT_TERMS = {"KBAgeGroup", "KBSex", "KBSkinType", "KBPhysiologicState"}
HIERARCHY_TYPES = {"KBDisease", "KBLesion", "KBSymptom", "KBClinicalSign", "KBSystemicFinding", "KBPresentation"}
RELATIONS = {
    "IS_A": (HIERARCHY_TYPES, HIERARCHY_TYPES),
    "PART_OF": ({"KBBodySite", "KBCriteriaSet"}, {"KBBodySite", "KBCriteriaSet"}),
    "HAS_PRESENTATION": ({"KBDisease"}, {"KBPresentation"}),
    "LESION": ({"KBPresentation"}, {"KBLesion"}),
    "COLOR": ({"KBPresentation"}, {"KBColor"}),
    "CONFIGURATION": ({"KBPresentation"}, {"KBConfiguration"}),
    "SITE": ({"KBPresentation"}, {"KBBodySite"}),
    "DISTRIBUTION": ({"KBPresentation"}, {"KBDistribution"}),
    "WITH_SYMPTOM": ({"KBPresentation"}, {"KBSymptom"}),
    "HAS_CLINICAL_SIGN": ({"KBDisease"}, {"KBClinicalSign"}),
    "HAS_SYSTEMIC_FINDING": ({"KBDisease"}, {"KBSystemicFinding"}),
    "CAUSED_BY": ({"KBDisease"}, {"KBPathogen"}),
    "SECONDARY_TO": ({"KBLesion"}, {"KBSymptom"}),
    "EVOLVES_TO": ({"KBPresentation"}, {"KBPresentation"}),
    "PRODUCES": ({"KBPathogen"}, {"KBPresentation"}),
    "IN_CONTEXT": (PATTERNS - {"KBContext"}, {"KBContext"}),
    "REQUIRES": ({"KBCriteriaSet"}, CRITERIA_TARGETS),
    "COUNTS_TOWARD": ({"KBCriteriaSet"}, CRITERIA_TARGETS),
    "APPLIES_TO": ({"KBCriteriaSet"}, {"KBDisease"}),
    "IMPLIES": ({"KBCriteriaSet"}, {"KBCareLevel", "KBAdvice"}),
    "BETWEEN": ({"KBContrast"}, {"KBDisease"}),
    "ON_FEATURE": ({"KBContrast"}, {"KBPresentation", "KBClinicalSign", "KBSystemicFinding", "KBTestInterpretation", "KBTriggerPattern"}),
    "EXPOSURE": ({"KBTriggerPattern"}, {"KBDrug", "KBExposure", "KBAllergen"}),
    "RESULTS_IN": ({"KBTriggerPattern"}, {"KBPresentation", "KBSystemicFinding"}),
    "CHARACTERIZES": ({"KBTriggerPattern"}, {"KBDisease"}),
    "OF_TEST": ({"KBTestInterpretation"}, {"KBTest"}),
    "FINDING": ({"KBTestInterpretation"}, {"KBTestFinding"}),
    "INDICATES": ({"KBTestInterpretation"}, {"KBDisease", "KBPathogen", "KBAllergen"}),
    "HAS_COURSE": ({"KBDisease"}, {"KBCourse"}),
    "HAS_MECHANISM": ({"KBDisease"}, {"KBMechanism"}),
    "MORE_COMMON_IN": ({"KBDisease"}, CONTEXT_TERMS),
    "COMPLICATION_OF": ({"KBDisease"}, {"KBDisease"}),
    "ASSOCIATED_WITH": ({"KBDisease"}, {"KBDisease"}),
    "PRECURSOR_OF": ({"KBDisease"}, {"KBDisease"}),
    "DEFINED_BY": ({"KBContext"}, CONTEXT_TERMS),
    "FAVORS": ({"KBExposure", "KBPhysiologicState"}, {"KBPathogen"}),
    "ELICITED_ON": ({"KBClinicalSign"}, {"KBLesion"}),
    "INCLUDES_SITE": ({"KBDistribution"}, {"KBBodySite"}),
    "EXAMINES": ({"KBTestInterpretation"}, {"KBPresentation"}),
    "CONFIRMED_BY": ({"KBTriggerPattern"}, {"KBTestInterpretation"}),
    "ALTERNATIVE_TO": ({"KBCriteriaSet"}, {"KBCriteriaSet"}),
    "FROM": (ATOM_TYPES | PATTERNS, {"KBSource"}),
}
DERIVED_PRESENTATION = {
    "LESION": "HAS_LESION", "COLOR": "HAS_COLOR", "CONFIGURATION": "HAS_CONFIGURATION",
    "DISTRIBUTION": "HAS_DISTRIBUTION", "SITE": "AT_SITE", "WITH_SYMPTOM": "HAS_SYMPTOM",
}
DERIVED_RELATIONS = set(DERIVED_PRESENTATION.values()) | {
    "INDUCED_BY", "HAS_TEST", "TRIGGERED_BY", "DIFFERENTIAL", "CONTRASTS_WITH",
}
SAME_TYPE_RELATIONS = {"IS_A", "PART_OF"}
ACYCLIC_RELATIONS = SAME_TYPE_RELATIONS | {"EVOLVES_TO"}
CORE_ATOM_TYPES = {
    "KBDisease", "KBSymptom", "KBDrug", "KBLesion", "KBColor", "KBConfiguration", "KBDistribution",
    "KBBodySite", "KBClinicalSign", "KBSystemicFinding", "KBTest", "KBPathogen", "KBCareLevel",
}
CORE_TYPES = CORE_ATOM_TYPES | PATTERNS
CORE_RELATION_NAMES = {
    "IS_A", "PART_OF", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING", "CAUSED_BY", "SECONDARY_TO",
    "HAS_PRESENTATION", "LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM",
    "EVOLVES_TO", "PRODUCES", "IN_CONTEXT", "REQUIRES", "COUNTS_TOWARD", "APPLIES_TO", "IMPLIES",
    "BETWEEN", "ON_FEATURE", "EXPOSURE", "RESULTS_IN", "CHARACTERIZES", "OF_TEST", "INDICATES",
}
CORE_RELATIONS = {
    rel: (RELATIONS[rel][0] & CORE_TYPES, RELATIONS[rel][1] & CORE_TYPES) for rel in CORE_RELATION_NAMES
}
CORE_RELATIONS["PART_OF"] = ({"KBBodySite"}, {"KBBodySite"})
NODE_FIELDS = {
    "KBPresentation": {"severity", "size", "number"},
    "KBContext": {"stage", "variant", "age_group", "skin_type", "state"},
    "KBContrast": {"note_vi", "askable"},
    "KBTriggerPattern": {"effect", "latency_min", "latency_max", "unit"},
    "KBTestInterpretation": {"when"},
    "KBCriteriaSet": {"kind", "rule", "name"},
}
EDGE_FIELDS = {
    "IS_A": {"relation"},
    "HAS_PRESENTATION": {"freq", "characteristic", "polarity", "group"},
    "HAS_CLINICAL_SIGN": {"freq", "polarity"},
    "HAS_SYSTEMIC_FINDING": {"freq", "polarity"},
    "SITE": {"laterality"},
    "BETWEEN": {"value", "detail_vi"},
    "INDICATES": {"polarity", "strength"},
    "EVOLVES_TO": {"interval"},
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


class Vocabulary(StrictModel):
    version: str = Field(min_length=1)
    terms: list[Term] = Field(min_length=1)


class ValueDecision(StrictModel):
    mapping: Literal["standard", "internal"]
    standard_ids: list[str] = Field(default_factory=list)
    reference: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_mapping(self) -> "ValueDecision":
        if (self.mapping == "standard") != bool(self.standard_ids):
            raise ValueError("Chỉ ánh xạ standard có danh sách ID đối chiếu")
        if any(not re.fullmatch(r"[A-Za-z][\w-]*:[\w.\-]+", code) for code in self.standard_ids):
            raise ValueError("Mã đối chiếu cần có dạng hệ_mã:giá_trị")
        return self


class Normalization(StrictModel):
    approved_by: str = Field(min_length=1)
    scope_sha256: str
    vocabulary_sha256: str
    values: dict[str, ValueDecision] = Field(min_length=1)


class Section(StrictModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    disease_id: str
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    start_text: str | None = Field(default=None, min_length=1)
    end_text: str | None = Field(default=None, min_length=1)


class Book(StrictModel):
    document_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    edition: str = Field(min_length=1)
    original_pages: list[int] = Field(min_length=1)
    sections: list[Section] = Field(min_length=1)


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


class SourceDraft(StrictModel):
    section_id: str = Field(min_length=1)
    original_page: int = Field(ge=1)
    draft: Draft


class PresentationPart(StrictModel):
    relation: Literal["LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM"]
    term: str = Field(min_length=1)
    properties: Properties = Field(default_factory=dict)


class PresentationDraft(StrictModel):
    quote: str = Field(min_length=8)
    polarity: Literal["present", "absent"]
    properties: Properties = Field(default_factory=dict)
    parts: list[PresentationPart] = Field(min_length=1)

    def as_graph(self, disease_id: str) -> Draft:
        nodes = [
            Node(ref="disease", kind="KBDisease", term=disease_id),
            Node(ref="presentation", kind="KBPresentation", properties=self.properties),
        ]
        edges = [
            Edge(source="disease", relation="HAS_PRESENTATION", target="presentation",
                 properties={"polarity": self.polarity}),
        ]
        for i, part in enumerate(self.parts):
            ref = f"part-{i}"
            nodes.append(Node(ref=ref, kind=next(iter(RELATIONS[part.relation][1])), term=part.term))
            edges.append(Edge(source="presentation", relation=part.relation, target=ref, properties=part.properties))
        return Draft(quote=self.quote, nodes=nodes, edges=edges)


class Approval(StrictModel):
    candidate_id: str
    reviewer: str = Field(min_length=1)
    decision: Literal["approved", "rejected", "conflict"]


class Review(StrictModel):
    snapshot: str
    decisions: list[Approval] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_decisions(self) -> "Review":
        ids = [d.candidate_id for d in self.decisions]
        if len(set(ids)) != len(ids):
            raise ValueError("Mỗi candidate chỉ có một quyết định trong một bản review")
        return self
