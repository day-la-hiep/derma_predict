import asyncio
import hashlib
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from evaluation.dataset.paths import (
    OUT_DIR, SCIN_DIR, SKINCAP_DIR, STEP3_SELECTED, STEP4_CASES, get_repo_path, read_jsonl, update_meta, write_jsonl,
)

logger = logging.getLogger(__name__)

VI_DICTIONARY = Path(__file__).with_name("vi_dictionary.json")
TRANSLATIONS = OUT_DIR / "04_translations.json"
# đổi prompt thì tăng version để cache cũ không bị dùng nhầm
TRANSLATE_VERSION = "v1"
TRANSLATE_CONCURRENCY = 5
TRANSLATE_ATTEMPTS = 3
SCIN_GROUPS = ("textures", "body_parts", "symptoms", "other_symptoms")
# ô "không có triệu chứng" của form SCIN: cả nhóm là absent
SCIN_NONE_FLAG = {"symptoms": "no_relevant_experience", "other_symptoms": "no_relevant_symptoms"}
# nhóm chỉ ghi khi có (không suy ra absent): vị trí / kết cấu không tick không có nghĩa là "không phải chỗ đó"
SCIN_PRESENT_ONLY = {"textures", "body_parts"}

TRANSLATE_PROMPT = """Bạn chuyển các dữ kiện ca bệnh da liễu tiếng Anh thành lời người bệnh Việt Nam tự kể, để một bệnh nhân mô phỏng dùng khi trả lời bác sĩ.
Với từng dữ kiện (giữ đúng số thứ tự), trả về:
- text: câu tiếng Việt ngắn, ngôi thứ nhất, từ ngữ bình dân, KHÔNG nêu tên bệnh hay chẩn đoán, giữ đúng phủ định và con số.
- slot: một trong symptom, morphology, color, scale, location, distribution, duration, drug, disease, demographic, other.
- assertion: present (có), absent (không có / phủ nhận), family (người nhà bị), history (từng bị trước đây).
- visibility: patient (người bệnh tự biết hoặc tự nhìn thấy được), exam_only (chỉ bác sĩ biết: kết quả khám chuyên môn, soi da, sinh thiết, xét nghiệm, mô bệnh học).
Dữ kiện khám thực thể mà người bệnh nhìn thấy được (vd vết loét, mảng đỏ) thì viết lại thành lời người bệnh tả và để visibility=patient."""


class TranslatedFact(BaseModel):
    index: int = Field(description="Số thứ tự dữ kiện tiếng Anh, bắt đầu từ 1")
    text: str
    slot: Literal["symptom", "morphology", "color", "scale", "location", "distribution", "duration", "drug", "disease", "demographic", "other"]
    assertion: Literal["present", "absent", "family", "history"]
    visibility: Literal["patient", "exam_only"]


class TranslatedCase(BaseModel):
    facts: list[TranslatedFact]


def build_fact(slot: str, text: str, assertion: str, source_field: str) -> dict[str, Any]:
    return {"slot": slot, "text": text, "assertion": assertion, "visibility": "patient", "from": source_field}


def build_scin_facts(attrs: dict[str, Any], vi: dict[str, Any]) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for group in SCIN_GROUPS:
        chosen = set(attrs[group])
        answered = bool(chosen)
        none_flag = SCIN_NONE_FLAG.get(group)
        for value, (slot, text) in vi[group].items():
            if value in chosen:
                facts.append(build_fact(slot, text, "present", f"scin.{group}={value}"))
            elif answered and group not in SCIN_PRESENT_ONLY:
                # form "chọn tất cả mục đúng": nhóm đã trả lời thì mục không chọn là không có
                reason = f"scin.{group}={none_flag}" if none_flag in chosen else f"scin.{group}: không chọn {value}"
                facts.append(build_fact(slot, text, "absent", reason))
        for value in chosen - set(vi[group]) - {none_flag}:
            logger.warning("scin.%s=%s chưa có trong vi_dictionary, bỏ qua", group, value)
    if attrs["duration"] in vi["duration"]:
        facts.append(build_fact("duration", vi["duration"][attrs["duration"]], "present", f"scin.duration={attrs['duration']}"))
    return facts


def build_skincap_facts(attrs: dict[str, Any], vi: dict[str, Any]) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for attr in attrs["morphology"]:
        if attr not in vi:
            logger.warning("skincap thuộc tính %s chưa có trong vi_dictionary, bỏ qua", attr)
            continue
        slot, text = vi[attr]
        facts.append(build_fact(slot, text, "present", f"skincap.{attr}=1"))
    return facts


def get_translate_key(facts_en: list[str]) -> str:
    return hashlib.sha256(json.dumps([TRANSLATE_VERSION, TRANSLATE_PROMPT, facts_en]).encode()).hexdigest()


def is_complete(translated: dict[str, Any], facts_en: list[str]) -> bool:
    return sorted(f["index"] for f in translated["facts"]) == list(range(1, len(facts_en) + 1))


async def translate_case(facts_en: list[str], sem: asyncio.Semaphore) -> dict[str, Any] | None:
    from app.common.llm import get_model

    model = get_model(temperature=0).with_structured_output(TranslatedCase)
    body = "\n".join(f"{i}. {f.split('. ', 1)[-1]}" for i, f in enumerate(facts_en, 1))
    for attempt in range(1, TRANSLATE_ATTEMPTS + 1):
        try:
            async with sem:
                result = await model.ainvoke([SystemMessage(content=TRANSLATE_PROMPT), HumanMessage(content=body)])
        except Exception as exc:
            logger.warning("dịch fact lỗi lần %d: %s", attempt, exc)
            continue
        assert isinstance(result, TranslatedCase)
        out = result.model_dump()
        # đo thật: model đôi khi trả danh sách rỗng hoặc thiếu fact; nhận bản thiếu thì hồ sơ mất dữ kiện mà không ai biết
        if is_complete(out, facts_en):
            return out
        logger.warning("dịch fact lần %d trả %d/%d fact, thử lại", attempt, len(out["facts"]), len(facts_en))
    return None


async def translate_all(cases: list[dict[str, Any]], cache: dict[str, Any]) -> int:
    sem = asyncio.Semaphore(TRANSLATE_CONCURRENCY)
    todo = {get_translate_key(c["attributes"]["facts_en"]): c["attributes"]["facts_en"] for c in cases}
    todo = {k: v for k, v in todo.items() if k not in cache or not is_complete(cache[k], v)}
    results = await asyncio.gather(*(translate_case(v, sem) for v in todo.values()))
    for key, res in zip(todo, results):
        if res is None:
            cache.pop(key, None)
            logger.warning("dịch fact thất bại sau %d lần, ca này bị bỏ; chạy lại bước 4 để thử lại", TRANSLATE_ATTEMPTS)
            continue
        cache[key] = res
    return len(todo)


def build_craft_facts(case: dict[str, Any], cache: dict[str, Any]) -> list[dict[str, Any]] | None:
    facts_en = case["attributes"]["facts_en"]
    translated = cache.get(get_translate_key(facts_en))
    if translated is None or not is_complete(translated, facts_en):
        return None
    by_index = {f["index"]: f for f in translated["facts"]}
    return [{
        "slot": f["slot"], "text": f["text"], "assertion": f["assertion"], "visibility": f["visibility"],
        "from": f"craft_md.facts[{i}]", "text_en": facts_en[i - 1],
    } for i, f in sorted(by_index.items())]


def build_message(source: str, profile: dict[str, str], facts: list[dict[str, Any]]) -> str:
    """Tin nhắn duy nhất gửi hệ thống: mọi fact người bệnh tự biết, ghép bằng câu khung cố định (không LLM) để kiểm được."""
    told = [f for f in facts if f["visibility"] == "patient"]
    if source == "craft_md":
        # fact CRAFT-MD đã là câu ngôi thứ nhất, có sẵn phủ định / tiền sử ("Tôi không bị sốt")
        return " ".join(f["text"] for f in told)
    who = ", ".join(v for v in (profile.get("sex"), profile.get("age")) if v)
    present = [f for f in told if f["assertion"] == "present"]
    places = [f["text"] for f in present if f["slot"] == "location"]
    signs = [f["text"] for f in present if f["slot"] not in ("location", "duration")]
    durations = [f["text"] for f in present if f["slot"] == "duration"]
    absent = [f["text"] for f in told if f["assertion"] == "absent"]
    parts = [f"Tôi là {who}." if who else "", "Bác sĩ xem giúp tôi vùng da trong ảnh bị gì.",
             f"Vùng da {', '.join(places)}." if places else "", f"Tôi thấy: {', '.join(signs)}." if signs else ""]
    parts += [d[:1].upper() + d[1:] + "." for d in durations]
    parts.append(f"Tôi không bị: {', '.join(absent)}." if absent else "")
    return " ".join(p for p in parts if p)


def get_craft_profile(attrs: dict[str, Any]) -> dict[str, str]:
    sex = {"male": "nam", "female": "nữ"}.get(attrs["sex"].lower(), "")
    age = attrs["age"].replace("years", "tuổi").replace("year", "tuổi").replace("months", "tháng").replace("month", "tháng")
    return {"age": age, "sex": sex}


def run() -> None:
    vi = json.loads(VI_DICTIONARY.read_text(encoding="utf-8"))
    cases = read_jsonl(STEP3_SELECTED)
    cache = json.loads(TRANSLATIONS.read_text(encoding="utf-8")) if TRANSLATIONS.exists() else {}
    called = asyncio.run(translate_all([c for c in cases if c["source"] == "craft_md"], cache))
    TRANSLATIONS.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    out: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()
    for case in cases:
        attrs = case["attributes"]
        if case["source"] == "scin":
            # ảnh SCIN tải riêng bằng fetch_scin_images; ca thiếu file vẫn giữ, chỉ gửi lời kể
            images = [get_repo_path(SCIN_DIR / p) for p in case["images"] if (SCIN_DIR / p).is_file()]
            profile = {"age": vi["scin"]["age_group"].get(attrs["age_group"], ""), "sex": vi["scin"]["sex"].get(attrs["sex"], "")}
            facts = build_scin_facts(attrs, vi["scin"])
        elif case["source"] == "skincap":
            images = [get_repo_path(SKINCAP_DIR / p) for p in case["images"]]
            profile = {"age": "", "sex": ""}
            facts = build_skincap_facts(attrs, vi["skincap_morphology"])
        else:
            images = []
            profile = get_craft_profile(attrs)
            craft = build_craft_facts(case, cache)
            if craft is None:
                skipped["craft_md: chưa dịch được"] += 1
                continue
            facts = craft
        out.append({
            "id": case["id"], "set": case["set"], "source": case["source"], "source_id": case["source_id"],
            "source_ref": case["source_ref"], "gold": case["gold"], "images": images,
            # nhóm bệnh do tác giả SkinCAP gán: nhầm cùng / khác nhóm, ác tính
            "groups": {"group3": attrs["group3"], "group9": attrs["group9"]} if case["source"] == "skincap" else {},
            "patient": {"profile": profile, "facts": facts, "message": build_message(case["source"], profile, facts)},
        })
    n = write_jsonl(STEP4_CASES, out)
    slots = Counter(f["slot"] for c in out for f in c["patient"]["facts"])
    update_meta("step4_build_patients", {
        "cases": dict(Counter(c["set"] for c in out)), "skipped": dict(skipped),
        "cases_with_images": sum(1 for c in out if c["images"]), "llm_calls": called,
        "translate_model_version": TRANSLATE_VERSION, "facts_by_slot": dict(slots),
        "exam_only_facts": sum(1 for c in out for f in c["patient"]["facts"] if f["visibility"] == "exam_only"),
    })
    logger.info("bước 4: %d hồ sơ %s, gọi LLM %d lần, bỏ %s", n, dict(Counter(c["set"] for c in out)), called, dict(skipped))
