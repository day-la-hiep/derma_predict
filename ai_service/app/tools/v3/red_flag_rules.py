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


def _group_hit(group: dict[str, Any], facts: list[Fact]) -> bool:
    # Chỉ khớp từ khoá trên lời kể (tiếng Việt + tiếng Anh); id KG cũ trong `ids` không còn dùng.
    keywords = [k.lower() for k in group.get("keywords") or []]
    return any(f.assertion == "present" and any(k in f"{f.text} {f.text_en}".lower() for k in keywords) for f in facts)


def check_red_flags(
    facts: list[Fact], hypotheses: Sequence[DiseaseCandidate],
) -> list[dict[str, str]]:
    """Luật cứng, không LLM: bệnh nguy hiểm lọt top đầu, hoặc đủ một tổ hợp dấu hiệu."""
    rules = load_rules()
    flags: list[dict[str, str]] = []
    urgent = {d["id"]: d["name"] for d in rules["urgent_diseases"]}
    for hyp in hypotheses[:URGENT_TOP_N]:
        if hyp.disease_id in urgent:
            flags.append({"name": f"nghi {urgent[hyp.disease_id]}", "reason": f"{hyp.name} nằm trong {URGENT_TOP_N} giả thuyết đầu", "urgency": "urgent"})
    # Thuốc trong hồ sơ đã nạp thành Fact(slot="drug", source="history"); dị ứng nằm slot khác nên không bị tính
    has_drug = any(f.slot == "drug" and f.assertion == "present" for f in facts)
    hits = {name: _group_hit(group, facts) for name, group in rules["symptom_groups"].items()} | {"recent_drug": has_drug}
    for combo in rules["combos"]:
        if all(hits.get(part, False) for part in combo["all"]):
            flags.append({"name": combo["name"], "reason": " + ".join(combo["all"]), "urgency": combo["urgency"]})
    return flags


def get_urgency(flags: list[dict[str, str]]) -> str:
    return max((f["urgency"] for f in flags), key=lambda u: _LEVEL.get(u, 0), default="routine")
