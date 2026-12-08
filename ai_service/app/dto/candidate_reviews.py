from __future__ import annotations

from pydantic import BaseModel


class CandidateReviews(BaseModel):
    candidates: list[CandidateReview]


class CandidateReview(BaseModel):
    disease_id: str
    explanation: str
    additional_information: list[str]
