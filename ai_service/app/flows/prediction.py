import asyncio
import json
import logging

from derma_shared.core_prediction import (
    CorePrediction,
    CorePredictionInput,
    PatientComponent,
    PatientTestResult,
    PatientPresentation,
    PresentationRole,
)
from derma_shared.disease_concepts import get_concept_table
from langchain_core.messages import HumanMessage, SystemMessage

from app.clients import KnowledgeClient
from app.common.evidence import get_cited_ids, keep_known_cites, number_sources
from app.common.llm import get_model
from app.dto.candidate_reviews import CandidateReview, CandidateReviews
from app.dto.diagnosis import DiagnosisInput
from app.dto.normalized_facts import ExtraFacts
from app.prompt.prediction_prompt import DISCLAIMER, NORMALIZE_SYSTEM, REVIEW_SYSTEM

logger = logging.getLogger(__name__)
FEVER_THRESHOLD = 38.0


async def run_diagnosis(form: DiagnosisInput, knowledge: KnowledgeClient) -> dict:
    intake = build_prediction_input(form)
    warning = None
    try:
        unresolved = await normalize_extra_fields(form, intake, knowledge)
        if unresolved:
            # nêu đúng giá trị để bác sĩ biết dữ kiện nào không được tính điểm
            values = ", ".join(dict.fromkeys(unresolved.values()))
            warning = f"Chưa ánh xạ được vào graph: {values}. Điểm chỉ dựa trên dữ kiện đã ánh xạ."
    except Exception as exc:
        logger.warning("Không chuẩn hoá được trường bổ sung: %s", exc)
        warning = "Chưa chuẩn hoá được trường bổ sung; đang so khớp các thuật ngữ đã chọn."
    prediction = CorePrediction.model_validate(
        await knowledge._post("/internal/graph/match-presentations", intake.model_dump())
    )
    warning = " ".join(filter(None, [warning, *prediction.warnings])) or None
    candidates = prediction.candidates[:3]
    steps = ["intake", "graph_match"]
    reviews: dict[str, CandidateReview] = {}
    sources: list[dict] = []
    if candidates:
        profiles = await knowledge._post(
            "/internal/graph/expand-diseases", {"disease_ids": [c.disease_id for c in candidates]}
        )
        chunks = await asyncio.gather(*(knowledge.search_semantic(c.name, 3) for c in candidates))
        sources = number_sources(chunks)
        source_ids = {source["id"] for source in sources}
        steps.extend(["gather", "label"])
        try:
            review = (
                await get_model()
                .with_structured_output(CandidateReviews, method="function_calling")
                .ainvoke(
                    [
                        SystemMessage(content=REVIEW_SYSTEM),
                        HumanMessage(
                            content=json.dumps(
                                {
                                    "form": form.model_dump(),
                                    "graph_input": intake.model_dump(),
                                    "candidates": [c.model_dump() for c in candidates],
                                    "profiles": profiles,
                                    "sources": [
                                        {k: source[k] for k in ("id", "title", "section", "pages", "text")}
                                        for source in sources
                                    ],
                                },
                                ensure_ascii=False,
                            )
                        ),
                    ]
                )
            )
            if not isinstance(review, CandidateReviews):
                raise ValueError("Model không trả CandidateReviews")
            # model vẫn có thể ghi id không tồn tại: bỏ đi để không trỏ tới nguồn ảo
            for item in review.candidates:
                item.explanation = keep_known_cites(item.explanation, source_ids)
            reviews = {
                c.disease_id: c for c in review.candidates if c.disease_id in {item.disease_id for item in candidates}
            }
            steps.append("reflect")
        except Exception as exc:
            logger.warning("Không đối chiếu được bằng LLM: %s", exc)
            warning = " ".join(filter(None, [warning, "Chưa đối chiếu được bằng LLM; đang hiển thị kết quả so khớp graph."]))
    output = []
    concepts = get_concept_table()
    for c in candidates:
        review = reviews.get(c.disease_id)
        # điểm graph = tổng IDF của mỗi node giá trị khớp (mỗi node tính một lần), cùng công thức với knowledge
        score_parts: dict[str, dict] = {}
        for m in c.matches:
            if m.agrees and m.present and (m.graph_id or "") not in score_parts:
                score_parts[m.graph_id or ""] = {"name": m.graph_name, "role": m.role, "weight": m.specificity}
        for test in c.test_scores:
            score_parts[f"test:{test.test_id}"] = {
                "name": f"{test.name}: {test.result}", "role": "TEST_FINDING", "weight": test.weight,
                "evidence": test.evidence.model_dump(),
            }
        output.append(
            {
                "disease_id": c.disease_id,
                "name": c.name,
                "score": c.score,
                "score_parts": sorted(score_parts.values(), key=lambda part: -part["weight"]),
                "graph_ids": sorted({concepts.resolve(i) for i in [c.disease_id, *c.ancestor_ids]}),
                "confidence": "vừa" if c.match and c.match.coverage == "complete" else "thấp",
                "matched": list(dict.fromkeys(m.graph_name for m in c.matches if m.agrees)) + [f"{t.name}: {t.result}" for t in c.test_scores if t.polarity == "supports"],
                "missing": c.match.missing if c.match else [],
                "contradicted": list(
                    dict.fromkeys(
                        [m.graph_name for m in c.matches if not m.agrees] + (c.match.contradicted if c.match else [])
                        + [f"{t.name}: {t.result}" for t in c.test_scores if t.polarity == "rules_out"]
                    )
                ),
                "explanation": review.explanation if review else "",
                "additionalInformation": review.additional_information if review else [],
                "evidence": c.evidence.model_dump(),
            }
        )
    cited = get_cited_ids(json.dumps([item["explanation"] for item in output], ensure_ascii=False))
    return {
        "candidates": output,
        "sources": [source for source in sources if source["id"] in cited],
        # danh sách xếp hạng chỉ theo điểm tri thức, dài hơn top 3 để bác sĩ so với xếp hạng theo ảnh
        "graph_ranking": [
            {"disease_id": c.disease_id, "name": c.name, "score": c.score, "graph_ids": sorted({concepts.resolve(i) for i in [c.disease_id, *c.ancestor_ids]})}
            for c in prediction.candidates[:10]
        ],
        "steps": steps + ["answer"],
        "warning": warning,
        "disclaimer": DISCLAIMER,
    }


def build_prediction_input(form: DiagnosisInput) -> CorePredictionInput:
    groups: list[PatientPresentation] = []
    findings: list[PatientComponent] = []

    def component(value: str, role: PresentationRole, ref: str, present: bool = True) -> PatientComponent:
        return PatientComponent(
            fact_id=ref, role=role, text=value[:120], present=present, source_ref=ref, graph_id=value
        )

    for lesion in form.lesions:
        parts: list[PatientComponent] = []
        fields: list[tuple[str, list[str], PresentationRole]] = [
            ("types", lesion.types, "LESION"),
            ("colors", lesion.colors, "COLOR"),
            ("surfaces", lesion.surfaces, "FEATURE"),
            ("shape", lesion.shape, "CONFIGURATION"),
            ("borders", lesion.borders, "FEATURE"),
            ("distribution", lesion.distribution, "DISTRIBUTION"),
            ("sites", lesion.sites, "SITE"),
            ("palpation", lesion.palpation, "FEATURE"),
        ]
        for field, values, role in fields:
            parts.extend(component(value, role, f"lesions.{lesion.id}.{field}.{i}") for i, value in enumerate(values))
        if parts:
            groups.append(PatientPresentation(presentation_id=lesion.id, components=parts))
    for value, symptom in form.symptoms.items.items():
        if symptom.state != "unknown":
            findings.append(component(value, "WITH_SYMPTOM", f"symptoms.items.{value}", symptom.state == "yes"))
    finding_fields: list[tuple[str, list[str], PresentationRole]] = [
        ("symptoms.systemic", form.symptoms.systemic, "WITH_SYMPTOM"),
        ("history.diseases", form.history.diseases, "HISTORY"),
        ("history.drugs", [drug.name for drug in form.history.drugs if drug.name], "DRUG"),
        ("history.exposures", form.history.exposures, "EXPOSURE"),
        ("history.allergies", form.history.allergies, "EXPOSURE"),
    ]
    for field, values, role in finding_fields:
        for i, value in enumerate(values):
            findings.append(component(value, role, f"{field}.{i}"))
    for test in form.tests:
        findings.extend(
            component(value, "TEST_FINDING", f"tests.{test.id}.findings.{i}") for i, value in enumerate(test.findings)
        )
    temperature = form.general.temperature.replace(",", ".").strip()
    if temperature:
        try:
            if float(temperature) >= FEVER_THRESHOLD:
                # chưa có ID: graph tra theo tên "sốt" trong SystemicFinding
                findings.append(
                    PatientComponent(
                        fact_id="general.temperature",
                        role="WITH_SYMPTOM",
                        text="sốt",
                        text_en="fever",
                        present=True,
                        source_ref="general.temperature",
                    )
                )
        except ValueError:
            logger.warning("Nhiệt độ không phải số, bỏ qua khi so khớp: %r", form.general.temperature)
    for sign in form.signs:
        if sign.name and sign.result in ("Dương tính", "Âm tính"):
            findings.append(component(sign.name, "WITH_SYMPTOM", f"signs.{sign.id}", sign.result == "Dương tính"))
    return CorePredictionInput(presentations=groups, findings=findings, tests=[
        PatientTestResult(source_ref=f"tests.{test.id}", test_id=test.name, result=test.result.strip())
        for test in form.tests if test.name and test.result.strip()
    ])


async def normalize_extra_fields(
    form: DiagnosisInput, intake: CorePredictionInput, knowledge: KnowledgeClient
) -> dict[str, str]:
    # Chỉ chuẩn hoá phần chưa có ID; nhận định bệnh không được biến thành dữ kiện.
    extra = {
        "patient": form.patient.model_dump(),
        "extent": form.extent.model_dump(),
        "symptoms": {
            "other": form.symptoms.other,
            "course": form.symptoms.course,
            "duration": form.symptoms.duration,
            "durationUnit": form.symptoms.durationUnit,
        },
        "lesions": {
            lesion.id: {
                k: v
                for k, v in lesion.model_dump().items()
                if k in ("scale", "length", "width", "diameter", "other", "count", "depth")
            }
            for lesion in form.lesions
        },
        # `id` dòng là uuid của FE, không phải dữ kiện; nghiệm pháp có kết quả Dương/Âm tính đã vào graph ở build_prediction_input
        "signs": [
            r.model_dump(exclude={"id"}) for r in form.signs if r.name and r.result not in ("Dương tính", "Âm tính")
        ],
        "nerves": [r.model_dump(exclude={"id"}) for r in form.nerves if r.nerve],
        "motorSensory": [r.model_dump(exclude={"id"}) for r in form.motorSensory if r.site],
        # Kết quả xét nghiệm chỉ so khớp theo OF_TEST/INDICATES, không tách thành dữ kiện chung làm tính điểm hai lần.
        "tests": [],
        "history": {
            k: v
            for k, v in form.history.model_dump().items()
            if k
            in (
                "treatments",
                "response",
                "contact",
                "contactWho",
                "family",
                "chiefComplaint",
                "courseDescription",
                "surgery",
                "habits",
            )
        },
    }
    raw: dict[str, str] = {}

    def flatten(value: object, ref: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                flatten(item, f"{ref}.{key}" if ref else str(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                flatten(item, f"{ref}.{index}")
        elif isinstance(value, str) and value.strip() and value not in ("unknown", "năm", "ngày", "tháng", "tuần"):
            raw[ref] = value

    flatten(extra, "")
    if not raw:
        return {}
    extracted = (
        await get_model()
        .with_structured_output(ExtraFacts, method="function_calling")
        .ainvoke(
            [
                SystemMessage(content=NORMALIZE_SYSTEM),
                HumanMessage(content=json.dumps(raw, ensure_ascii=False)),
            ]
        )
    )
    if not isinstance(extracted, ExtraFacts):
        raise ValueError("Model không trả ExtraFacts")
    facts = [f for f in extracted.facts if f.source_ref in raw and 0 < len(f.text.strip()) <= 120][:50]
    if not facts:
        return raw
    resolved = await knowledge._post(
        "/internal/graph/resolve-values", {"items": [{"role": f.role, "text": f.text} for f in facts]}
    )
    unresolved = set(raw)
    for fact, value in zip(facts, resolved["items"], strict=True):
        if not value.get("graph_id"):
            continue
        component = PatientComponent(
            fact_id=fact.source_ref,
            role=fact.role,
            text=fact.text,
            present=fact.present,
            source_ref=fact.source_ref,
            graph_id=value["graph_id"],
        )
        group_id = fact.source_ref.split(".")[1] if fact.source_ref.startswith("lesions.") else None
        group = next((g for g in intake.presentations if g.presentation_id == group_id), None)
        if group:
            group.components.append(component)
        elif group_id:
            intake.presentations.append(PatientPresentation(presentation_id=group_id, components=[component]))
        else:
            intake.findings.append(component)
        unresolved.discard(fact.source_ref)
    return {ref: raw[ref] for ref in sorted(unresolved)}
