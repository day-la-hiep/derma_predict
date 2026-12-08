from pydantic import BaseModel


class MedicalRecord(BaseModel):
    summary: str
    reasoning: str
    definitive_diagnosis: str
    stage_diagnosis: str
    complication_diagnosis: str
    differential_diagnosis: list[str]
    suggested_tests: list[str]
    local_treatment: str
    systemic_treatment: str
    surgical_treatment: str
    follow_up: str
    prognosis: str
    prevention: str
