import json
import logging
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Any

from derma_shared.core_prediction import DiseaseCandidate

from app.state.v3.facts import Fact

logger = logging.getLogger(__name__)

_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "v3" / "red_flags.json"
URGENT_TOP_N = 3
_LEVEL = {"routine": 0, "soon": 1, "urgent": 2}


@cache
def load_rules() -> dict[str, Any]:
    return json.loads(_RULES_PATH.read_text(encoding="utf-8"))


def has_symptom_group(group: dict[str, Any], facts: list[Fact]) -> bool:
    # Chỉ khớp từ khoá trên lời kể (tiếng Việt + tiếng Anh); id KG cũ trong `ids` không còn dùng.
    keywords = [keyword.lower() for keyword in group.get("keywords") or []]
    for fact in facts:
        if fact.assertion != "present":
            continue
        fact_text = f"{fact.text} {fact.text_en}".lower()
        if any(keyword in fact_text for keyword in keywords):
            return True
    return False


def check_red_flags(
    facts: list[Fact], hypotheses: Sequence[DiseaseCandidate],
) -> list[dict[str, str]]:
    """Luật cứng, không LLM: bệnh nguy hiểm lọt top đầu, hoặc đủ một tổ hợp dấu hiệu."""
    rules = load_rules()
    flags: list[dict[str, str]] = []
    urgent_names = {disease["id"]: disease["name"] for disease in rules["urgent_diseases"]}
    for hypothesis in hypotheses[:URGENT_TOP_N]:
        if hypothesis.disease_id in urgent_names:
            flags.append({"name": f"nghi {urgent_names[hypothesis.disease_id]}",
                          "reason": f"{hypothesis.name} nằm trong {URGENT_TOP_N} giả thuyết đầu", "urgency": "urgent"})

    matched_groups: dict[str, bool] = {}
    for name, group in rules["symptom_groups"].items():
        matched_groups[name] = has_symptom_group(group, facts)
    # Thuốc trong hồ sơ đã nạp thành Fact(slot="drug", source="history"); dị ứng nằm slot khác nên không bị tính
    matched_groups["recent_drug"] = any(fact.slot == "drug" and fact.assertion == "present" for fact in facts)

    for combo in rules["combos"]:
        if all(matched_groups.get(part, False) for part in combo["all"]):
            flags.append({"name": combo["name"], "reason": " + ".join(combo["all"]), "urgency": combo["urgency"]})
    return flags


def get_urgency(flags: list[dict[str, str]]) -> str:
    urgency = "routine"
    for flag in flags:
        if _LEVEL.get(flag["urgency"], 0) > _LEVEL.get(urgency, 0):
            urgency = flag["urgency"]
    return urgency
