import asyncio
import logging
from typing import Literal, NamedTuple, cast

from derma_shared.disease_concepts import exact_key, normalize_name
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, create_model

from app.infra.llm import get_model
from app.infra.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)


class GraphValue(NamedTuple):
    id: str
    match: str


class VocabularyTerm(NamedTuple):
    id: str
    name: str
    name_en: str
    synonyms: list[str]
    labels: list[str]
    aspect: str = ""


async def load_vocabulary(neo4j: Neo4jClient, labels: set[str]) -> list[VocabularyTerm]:
    rows = await neo4j.run("""
        MATCH (n) WHERE any(label IN $labels WHERE label IN labels(n))
          AND coalesce(n.status, '') <> 'deprecated'
        RETURN n.id AS id, n.name AS name, n.name_en AS name_en,
               coalesce(n.synonyms, []) AS synonyms, labels(n) AS labels, coalesce(n.aspect, '') AS aspect
        ORDER BY n.id
    """, labels=sorted(labels))
    return [VocabularyTerm(row["id"], row["name"] or "", row["name_en"] or "", row["synonyms"], row["labels"], row["aspect"])
            for row in rows]


async def normalize_term(
    vocabulary: list[VocabularyTerm], labels: tuple[str, ...], text: str, text_en: str = "",
    graph_id: str | None = None, *, doctor: bool = False, allow_llm: bool = True,
) -> GraphValue | None:
    for label in labels:
        candidates = [term for term in vocabulary if label in term.labels]
        if not candidates:
            continue
        if graph_id and any(term.id == graph_id for term in candidates):
            return GraphValue(graph_id, "doctor" if doctor else "exact")
        for spelling in (text, text_en):
            # Khớp nguyên dấu trước rồi mới bỏ dấu: khoá bỏ dấu gộp "mông" với "móng"
            match_by_id: dict[str, str] = {}
            for fold in (exact_key, normalize_name):
                key = fold(spelling)
                if not key:
                    continue
                for term in candidates:
                    term_keys = {fold(name) for name in [term.name, term.name_en, *term.synonyms]}
                    if key not in term_keys:
                        continue
                    is_main_name = key in (fold(term.name), fold(term.name_en))
                    match_by_id[term.id] = "exact" if is_main_name else "synonym"
                if match_by_id:
                    break
            # khớp nhiều node thì không đoán
            if len(match_by_id) == 1:
                term_id, match = next(iter(match_by_id.items()))
                return GraphValue(term_id, match)

    term_by_id: dict[str, VocabularyTerm] = {}
    for term in vocabulary:
        if set(labels).intersection(term.labels):
            term_by_id[term.id] = term
    candidates = list(term_by_id.values())
    if not candidates or not allow_llm:
        return None
    ids = tuple(term.id for term in candidates)
    # Pydantic sinh enum từ chính các ID có trong graph để lời kể không tạo thêm giá trị.
    choices = Literal.__getitem__((*ids, "none"))  # type: ignore[attr-defined]
    schema = create_model("PatientFactChoice", graph_id=(choices, ...))
    try:
        model = get_model().with_structured_output(schema, method="function_calling")
        result = await asyncio.wait_for(model.ainvoke([
            SystemMessage(content="Chọn đúng một khái niệm đồng nghĩa với cụm từ. "
                                  "Nếu thiếu thông tin, chỉ gần nghĩa, hoặc cụm từ rộng hơn ứng viên, chọn none."),
            HumanMessage(content=f"Cụm từ: {text[:250]} / {text_en[:250]}\n" +
                         "\n".join(f"{term.id}: {term.name} / {term.name_en}" for term in candidates)),
        ]), timeout=12)
        if isinstance(result, BaseModel):
            chosen = cast(str, result.model_dump().get("graph_id"))
            if chosen in ids:
                return GraphValue(chosen, "llm")
    except Exception as exc:
        logger.warning("Không chuẩn hoá được dữ kiện bằng LLM: %s", type(exc).__name__)
    return None
