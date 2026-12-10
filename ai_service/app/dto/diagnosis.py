from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Tri = Literal["yes", "no", "unknown"]

class FormModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DiagnosisInput(FormModel):
    patient: PatientInfo
    lesions: list[Lesion]
    extent: Extent
    symptoms: Symptoms
    signs: list[SignRow]
    nerves: list[NerveRow]
    motorSensory: list[MotorSensoryRow]
    history: History
    tests: list[TestRow]
    impression: str
    general: GeneralExam = Field(default_factory=lambda: GeneralExam())


class PatientInfo(FormModel):
    age: str
    ageUnit: str
    sex: str
    occupation: str
    region: str
    states: list[str]

class Lesion(FormModel):
    id: str
    types: list[str]
    colors: list[str]
    surfaces: list[str]
    scale: Tri
    shape: list[str]
    borders: list[str]
    distribution: list[str]
    sites: list[str]
    length: str
    width: str
    diameter: str
    other: str = ""
    count: str = ""
    palpation: list[str] = Field(default_factory=list)
    depth: str = ""
    # bên và chi tiết của từng vùng BodySite; không tính điểm, chỉ để LLM giải thích và bác sĩ đọc
    siteNotes: dict[str, SiteNote] = Field(default_factory=dict)

    @field_validator("shape", mode="before")
    @classmethod
    def normalize_shape(cls, value: object) -> object:
        # Input cũ chỉ chọn một hình dạng vẫn đọc được sau khi chuyển sang chọn nhiều.
        if isinstance(value, str):
            return [value] if value else []
        return value


class GeneralExam(FormModel):
    pulse: str = ""
    temperature: str = ""
    systolic: str = ""
    diastolic: str = ""
    respiratoryRate: str = ""
    weight: str = ""


class SiteNote(FormModel):
    laterality: str = ""
    detail: str = ""


class Extent(FormModel):
    countRange: str
    count: str
    bsa: str

class SymptomEntry(FormModel):
    state: Tri
    severity: str

class Symptoms(FormModel):
    items: dict[str, SymptomEntry]
    other: str
    duration: str
    durationUnit: str
    course: str
    systemic: list[str]

class SignRow(FormModel):
    id: str
    name: str
    result: str
    sensation: str
    method: str
    site: str
    when: str

class NerveRow(FormModel):
    id: str
    nerve: str
    side: str
    enlarged: Tri
    tender: Tri

class MotorSensoryRow(FormModel):
    id: str
    site: str
    result: str

class DrugRow(FormModel):
    id: str
    name: str
    duration: str

class History(FormModel):
    chiefComplaint: str = ""
    courseDescription: str = ""
    surgery: str = ""
    habits: str = ""
    diseases: list[str]
    drugs: list[DrugRow]
    treatments: str
    response: str
    allergies: list[str]
    exposures: list[str]
    contact: Tri
    contactWho: str
    family: str

class TestParameter(FormModel):
    name: str
    value: str
    unit: str
    referenceRange: str
    flag: Literal["", "low", "high", "abnormal"]


class TestRow(FormModel):
    id: str
    name: str
    specimen: str
    site: str
    date: str
    result: str
    description: str
    findings: list[str] = Field(default_factory=list)  # ID TestFinding
    parameters: list[TestParameter] = Field(default_factory=list)


class DiagnosisReportInput(FormModel):
    doctor_instructions: str = Field(default="", max_length=2000)
    form: DiagnosisInput
    disease_id: str = Field(min_length=1, max_length=255)


class CnnScore(FormModel):
    disease: str = Field(min_length=1, max_length=120)
    confidence: float = Field(ge=0, le=1)
    disease_ids: list[str] = Field(default_factory=list)


class PredictInput(DiagnosisInput):
    # softmax của mọi lớp CNN (lấy max qua các ảnh), không chỉ top 5: số phần tử chính là K trong ln(p·K)
    cnn_scores: list[CnnScore] = Field(default_factory=list, max_length=200)


DiagnosisInput.model_rebuild()
