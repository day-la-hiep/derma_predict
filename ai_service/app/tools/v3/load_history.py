from typing import Any

from app.state.v3.facts import Assertion, Fact

# Vai trò trên graph theo dõi → slot của fact hội thoại (cùng tên với fact lời kể để gộp được).
_SLOT_OF_ROLE = {"LESION": "morphology", "COLOR": "color", "CONFIGURATION": "configuration", "SITE": "location",
                 "DISTRIBUTION": "distribution", "WITH_SYMPTOM": "symptom", "SYSTEMIC_FINDING": "symptom", "CLINICAL_SIGN": "symptom", "DRUG": "drug", "HISTORY": "disease", "COURSE": "duration"}


def load_history(graph_facts: list[dict[str, Any]]) -> list[Fact]:
    """Fact hiện hành của graph bệnh nhân + unmapped (`GET /internal/patient-facts/{id}`) → Fact `source="history"`; dị ứng tách khỏi slot `drug`."""
    facts: list[Fact] = []
    for raw in graph_facts:
        if raw.get("status") == "confirmed" or raw.get("role") in {"DIAGNOSIS", "AGE_GROUP"}:
            continue
        role = raw.get("role") or ""
        allergy = raw.get("relation") == "ALLERGIC_TO" or (role == "DRUG" and raw.get("kind") == "allergy")
        assertion: Assertion
        if raw.get("present") is False:
            assertion = "absent"
        elif raw.get("of") == "family":
            assertion = "family"
        elif role == "HISTORY":
            assertion = "history"
        else:
            assertion = "present"
        fact = Fact(slot="other" if allergy else _SLOT_OF_ROLE.get(role, "other"),
                    text=("dị ứng " if allergy else "") + (raw.get("label") or ""), source="history", assertion=assertion,
                    source_ref=str(raw.get("id") or ""), graph_id=raw.get("graph_id"))
        facts.append(fact)
    return facts
