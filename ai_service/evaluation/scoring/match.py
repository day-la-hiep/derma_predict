import math
from typing import Any

from derma_shared.disease_concepts import get_concept_table


def get_ids(disease_id: str) -> set[str]:
    """Id node → tập concept của bảng bệnh chuẩn (node trùng nghĩa về cùng một concept); id gộp ngoài bảng tách từng phần."""
    # tách phần: id gộp của KG ("18056_6572_…") hay của baseline ghép nhiều node, hai phía phải tách như nhau mới giao được
    table = get_concept_table()
    raw = disease_id.split(":", 1)[-1]
    return {table.resolve(raw), *(table.resolve(part) for part in raw.split("_"))} if raw else set()


def get_gold_ids(gold_ids: list[str] | set[str]) -> set[str]:
    """Concept được tính là đúng: chính gold và mọi thể / bệnh con (gold rộng như "tinea", đoán "tinea pedis" là đúng)."""
    table = get_concept_table()
    gold = {part for i in gold_ids for part in get_ids(i)}
    return gold | {d for g in gold for d in table.get_descendants(g)}


def get_family_ids(gold_ids: list[str] | set[str]) -> set[str]:
    """Đúng ở mức họ bệnh: thêm các bệnh cha (đoán "psoriasis" khi gold là "guttate psoriasis"); chỉ số phụ."""
    table = get_concept_table()
    gold = get_gold_ids(gold_ids)
    return gold | {a for g in gold for a in table.get_ancestors(g)}


def get_hit_rank(ranking: list[dict[str, Any]], gold_ids: list[str] | set[str], family: bool = False) -> int | None:
    """Hạng (từ 1) của mục đầu tiên trúng gold (family=True: trúng cả bệnh cha); None nếu không có."""
    gold = get_family_ids(gold_ids) if family else get_gold_ids(gold_ids)
    return next((i for i, item in enumerate(ranking, 1) if get_ids(item["disease_id"]) & gold), None)


def is_hit(rank: int | None, k: int) -> bool:
    return rank is not None and rank <= k


def get_reciprocal_rank(rank: int | None) -> float:
    return 1.0 / rank if rank else 0.0


def get_ndcg(ranking: list[dict[str, Any]], differential: list[dict[str, Any]], k: int = 5) -> tuple[float, float]:
    """nDCG@k theo trọng số chẩn đoán phân biệt của bác sĩ (bộ A); trả (nDCG, tỉ lệ trọng số bị bỏ vì nhãn không map được KG)."""
    total = sum(float(d.get("weight", 0)) for d in differential)
    mapped = [d for d in differential if d.get("ids")]
    kept = sum(float(d["weight"]) for d in mapped)
    if not mapped or kept <= 0:
        return 0.0, 1.0 if total else 0.0
    weights = [float(d["weight"]) / kept for d in mapped]
    used: set[int] = set()
    dcg = 0.0
    for i, item in enumerate(ranking[:k]):
        ids = get_ids(item["disease_id"])
        # mỗi nhãn gold chỉ tính một lần, ở mục đầu tiên trúng nó
        gain = sum(w for j, (d, w) in enumerate(zip(mapped, weights)) if j not in used and ids & get_gold_ids(d["ids"]))
        used |= {j for j, d in enumerate(mapped) if ids & get_gold_ids(d["ids"])}
        dcg += gain / math.log2(i + 2)
    ideal = sum(w / math.log2(i + 2) for i, w in enumerate(sorted(weights, reverse=True)[:k]))
    return (dcg / ideal if ideal else 0.0), (1 - kept / total if total else 0.0)


def get_group(item: dict[str, Any], kg_groups: dict[str, dict[str, str]]) -> str:
    """Nhóm SkinCAP (nine_partition_label) của một mục ranking; "" nếu không id nào có trong bảng nhóm."""
    # khoá bảng nhóm cũng có thể là id gộp: tách ra để khớp từng node
    by_part = {part: v["group9"] for key, v in kg_groups.items() for part in get_ids(key)}
    return next((by_part[i] for i in sorted(get_ids(item["disease_id"])) if i in by_part), "")
