import logging
from typing import Any

from derma_shared.disease_concepts import PREFIX, get_concept_table
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.prompt.v3.pre_diagnosis_prompts import PROPOSE_MORE
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.facts import Fact

logger = logging.getLogger(__name__)

# đề xuất độc lập (không xem danh sách KG / RAG) để không bám theo nguồn khác; nguồn LLM đưa bệnh đúng vào danh sách nhiều nhất (đo main-v2)
MAX_PROPOSED = 6


class ProposedDiseases(BaseModel):
    """Bản ghi nội bộ: bệnh nên cân nhắc thêm."""

    names: list[str] = Field(default_factory=lambda: list[str](), max_length=MAX_PROPOSED)


async def propose_more(ctx: AgentContext, facts: list[Fact]) -> list[dict[str, Any]]:
    lines = "\n".join(f"- {f.slot}: {f.text_en or f.text} ({f.assertion})" for f in facts if f.source != "history") or "(chưa có)"
    body = f"Dữ kiện:\n{lines}"
    result = await invoke_structured_with_retry(ctx, ProposedDiseases, [SystemMessage(content=PROPOSE_MORE), HumanMessage(content=body)])
    names = [n.strip() for n in result.names[:MAX_PROPOSED] if n.strip()]
    return await resolve_names(names)


async def resolve_names(names: list[str]) -> list[dict[str, Any]]:
    """Tên bệnh LLM nêu → node bệnh (dùng chung cho propose_more và revise); tên không khớp thì bỏ, có log."""
    if not names:
        return []
    # bảng bệnh chuẩn trước (tên đã kiểm), tên ngoài bảng mới tra gần đúng qua knowledge
    table = get_concept_table()
    in_table = {n: cid for n in names if (cid := table.find_by_name(n))}
    rest = [n for n in names if n not in in_table]
    ids = await get_knowledge_client().get_disease_ids(rest) if rest else {}
    out: list[dict[str, Any]] = []
    for name in names:
        if name in in_table:
            out.append({"disease_id": f"{PREFIX}{in_table[name]}", "name": name, "score": 0.0})
        elif ids.get(name):
            out.append({"disease_id": f"{PREFIX}{ids[name][0]}", "name": name, "score": 0.0})
        else:
            logger.warning("propose_more: '%s' không khớp node bệnh nào, bỏ", name)
    return out
