from typing import Literal

from pydantic import BaseModel, Field

PresentationRole = Literal["LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM"]


class PatientComponent(BaseModel):
    fact_id: str
    role: PresentationRole
    text: str = Field(min_length=1, max_length=120)
    text_en: str = Field(default="", max_length=120)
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
    text_en: str = Field(default="", max_length=120)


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


class CorePredictionInput(BaseModel):
    presentations: list[PatientPresentation]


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


class DiseaseCandidate(BaseModel):
    disease_id: str
    name: str
    match: PresentationMatch
    # nhóm / bệnh cha theo IS_A trong graph: nhãn CNN thường là nhóm nên so với cả các mã này
    ancestor_ids: list[str] = Field(default_factory=lambda: list[str]())


class CorePrediction(BaseModel):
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
