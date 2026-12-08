from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Speaker = Literal["doctor", "patient"]


class DescriptionFactsRequest(BaseModel):
    description: str
    known_facts: list[KnownFact] = Field(default_factory=list)
    speaker: Speaker = "doctor"


class KnownFact(BaseModel):
    fact_type: str
    label: str
    detail: str = ""
