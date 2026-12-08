from pydantic import BaseModel


class DiagnosisImage(BaseModel):
    name: str
    data: bytes
