from __future__ import annotations

from derma_shared.core_prediction import PresentationRole
from pydantic import BaseModel


class ExtraFacts(BaseModel):
    facts: list[ExtraFact]


class ExtraFact(BaseModel):
    source_ref: str
    role: PresentationRole
    text: str
    present: bool
