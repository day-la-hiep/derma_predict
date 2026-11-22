import asyncio
import logging
from typing import Any

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.state.v3.diagnosis import Hypothesis
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.middleware.tool_step_events import emit_tool_step
from app.tools.v3.build_evidence_table import get_evidence_facts, get_fact_id
from app.tools.v3.guideline_search import get_disease_role, search_by_disease, search_by_fact, search_guideline, to_disease_chunk
from app.tools.v3.reason_cot import RetrievalQuery
from app.tools.v3.ids import split_node_id

logger = logging.getLogger(__name__)

# 6 top + ≤ 6 LLM đề xuất + ≤ 3 × 2 vòng revise
MAX_CACHED = 20
# retrieve_more: số đoạn mỗi query, và trần đoạn mỗi bệnh sau khi gộp
MORE_TOP = 6
# tổng quan (≤ 8) + theo ô (≤ 2 mỗi fact, đã lọc độ liên quan) + retrieve_more
MAX_CHUNKS_PER_DISEASE = 20
# mỗi ô một lời gọi rerank qua OpenRouter (chờ mạng, không tốn CPU); 6 thì ~70 ô xếp hàng ~12 đợt. Chưa gặp 429 ở 16.
_FACT_SEARCH_CONCURRENCY = asyncio.Semaphore(16)


def merge_chunks(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gộp theo chunk_id; cùng một đoạn vừa tra theo bệnh vừa tra theo ô thì đối chiếu cả hàng, fact_keys là hợp của hai lần."""
    merged = {c["chunk_id"]: c for c in old}
    for chunk in new:
        prev = merged.get(chunk["chunk_id"])
        if prev is None:
            merged[chunk["chunk_id"]] = chunk
            continue
        merged[chunk["chunk_id"]] = {**prev, "scope": "row" if "row" in (prev.get("scope", "row"), chunk.get("scope", "row")) else "cell",
                                     "fact_keys": sorted({*prev.get("fact_keys", []), *chunk.get("fact_keys", [])})}
    return list(merged.values())[:MAX_CHUNKS_PER_DISEASE]


async def _chunks_for(hyp: Hypothesis) -> list[dict[str, Any]]:
    try:
        return await search_by_disease(hyp.disease_id, hyp.name)
    except Exception as exc:  # noqa: BLE001  # một bệnh lỗi thì bệnh khác vẫn có tài liệu
        logger.warning("retrieve: không lấy được guideline cho %s: %s", hyp.disease_id, exc)
        return []


async def retrieve(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    hyps = [Hypothesis.model_validate(x) for x in state.get("hypotheses", [])]
    keep = {h.disease_id for h in hyps}
    # cache theo bệnh; bệnh rơi khỏi top thì bỏ cho diag khỏi phình
    profiles = {k: v for k, v in state.get("profiles", {}).items() if k in keep}
    chunks = {k: v for k, v in state.get("chunks", {}).items() if k in keep}
    need_profile = [h for h in hyps if h.disease_id not in profiles]
    need_chunks = [h for h in hyps if h.disease_id not in chunks]
    if need_profile:
        try:
            raw = await get_knowledge_client().get_disease_profiles([split_node_id(h.disease_id)[1] for h in need_profile])
            profiles |= {f"disease:{k}": v for k, v in raw.items()}
        except Exception as exc:  # noqa: BLE001  # không có hồ sơ thì bảng bằng chứng rỗng cho bệnh đó, vẫn còn guideline
            logger.warning("retrieve: không lấy được hồ sơ bệnh: %s", exc)
    for hyp, found in zip(need_chunks, await asyncio.gather(*(_chunks_for(h) for h in need_chunks)), strict=True):
        chunks[hyp.disease_id] = found
    facts = get_evidence_facts([Fact.model_validate(x) for x in state.get("facts", [])])
    searched = {key for key in state.get("searched", []) if key.split("|", 1)[0] in keep}
    # tra theo ô mọi bệnh trong bảng nhưng chỉ fact "có": sách hiếm khi viết "<bệnh> không gây sốt", tra fact phủ định gần như toàn "không nói tới";
    # fact phủ định vẫn đối chiếu với đoạn tổng quan (cả hàng). Trước đây chỉ 5 bệnh đầu: bệnh đúng hạng 6–8 thiếu bằng chứng, khó leo lên.
    targets = [(h, f) for h in hyps for f in facts if f.assertion == "present" and f"{h.disease_id}|{get_fact_id(f)}" not in searched]
    found_by_cell = await asyncio.gather(*(_fact_chunks(h, f) for h, f in targets))
    for (hyp, fact), found in zip(targets, found_by_cell, strict=True):
        if found is None:
            continue
        searched.add(f"{hyp.disease_id}|{get_fact_id(fact)}")
        chunks[hyp.disease_id] = merge_chunks(chunks.get(hyp.disease_id, []), found)
    if targets:
        await emit_tool_step(runtime.context, "retrieve", {"cells": len(targets)},
                             f"tra {len(targets)} ô (bệnh, fact), giữ {sum(len(f or []) for f in found_by_cell)} đoạn đủ liên quan")
    # bệnh chỉ đến từ RAG chưa có tên: lấy tên trong hồ sơ
    named = [h.model_copy(update={"name": profiles[h.disease_id].get("name") or h.name}) if h.name == h.disease_id and h.disease_id in profiles else h for h in hyps]
    return {"profiles": dict(list(profiles.items())[:MAX_CACHED]), "chunks": dict(list(chunks.items())[:MAX_CACHED]),
            "hypotheses": [h.model_dump() for h in named], "searched": sorted(searched)}


async def _fact_chunks(hyp: Hypothesis, fact: Fact) -> list[dict[str, Any]] | None:
    async with _FACT_SEARCH_CONCURRENCY:
        try:
            return await search_by_fact(hyp.disease_id, hyp.name, get_fact_id(fact), fact.text_en or fact.node_name or fact.text)
        except Exception as exc:  # noqa: BLE001  # lỗi thì không đánh dấu đã tra, lượt sau thử lại; ô đó tạm "sách không nói tới"
            logger.warning("retrieve: tra ô (%s, %s) lỗi: %s", hyp.disease_id, fact.text, exc)
            return None


def resolve_disease_ids(raw: list[str], hypotheses: list[Hypothesis]) -> list[str]:
    # model đôi khi ghi tên bệnh thay mã (như fix_disease_ids của reflect); mã ngoài bảng thì bỏ
    by_key = {h.disease_id: h.disease_id for h in hypotheses} | {h.name.strip().lower(): h.disease_id for h in hypotheses}
    ids = [by_key[key] for item in raw if (key := item if item in by_key else item.strip().lower()) in by_key]
    if len(ids) < len(raw):
        logger.warning("retrieve_more: bỏ mã bệnh ngoài bảng %s", [item for item in raw if item not in by_key and item.strip().lower() not in by_key])
    return list(dict.fromkeys(ids))


def assign_chunks(found: list[dict[str, Any]], targets: list[Hypothesis], query: str = "") -> dict[str, list[dict[str, Any]]]:
    """Chia đoạn sách cho bệnh mà đoạn đó gắn nhãn (bệnh chính hoặc nhắc tới); đoạn không gắn bệnh nào trong bảng thì bỏ.
    Đoạn tra theo bệnh hoặc tra tự do đều đối chiếu cả hàng (mọi fact của bệnh)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for chunk in found:
        for hyp in targets:
            if role := get_disease_role(chunk, hyp.disease_id):
                out.setdefault(hyp.disease_id, []).append(to_disease_chunk(chunk, hyp.disease_id, role, query=query))
    return out


async def retrieve_more(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    from app.graph.v3.reflect import MAX_RETRIEVAL_ROUNDS

    attempts = state.get("retrieval_attempts", 0)
    if attempts >= MAX_RETRIEVAL_ROUNDS:
        return {}
    hypotheses = [Hypothesis.model_validate(item) for item in state.get("hypotheses", [])]
    by_id = {h.disease_id: h for h in hypotheses}
    queries = [RetrievalQuery.model_validate(item) for item in state.get("reflection", {}).get("retrieval_queries", [])[:2]]
    plans = [(q.query.strip(), resolve_disease_ids(q.disease_ids, hypotheses)) for q in queries if q.query.strip()]

    async def search(query: str, ids: list[str]) -> list[dict[str, Any]]:
        try:
            return await search_guideline(query, ids or None, top=MORE_TOP)
        except Exception as exc:  # noqa: BLE001  # một query lỗi thì query còn lại vẫn bổ sung được
            logger.warning("retrieve_more: tra '%s' lỗi: %s", query, exc)
            return []

    chunks = dict(state.get("chunks", {}))
    outside: list[str] = list(state.get("outside_mentions", []))
    added = 0
    for (query, ids), found in zip(plans, await asyncio.gather(*(search(q, ids) for q, ids in plans)), strict=True):
        assigned = assign_chunks(found, [by_id[i] for i in ids] if ids else hypotheses, query)
        if found and not assigned:
            logger.info("retrieve_more: '%s' ra %d đoạn nhưng không đoạn nào gắn bệnh trong bảng", query, len(found))
        # bệnh chính của mọi đoạn tìm được: reflect có thể đề nghị thêm làm giả thuyết (revise)
        outside += [i for chunk in found for i in chunk.get("primary_disease_ids") or []]
        for disease_id, items in assigned.items():
            before = {chunk["chunk_id"] for chunk in chunks.get(disease_id, [])}
            chunks[disease_id] = merge_chunks(chunks.get(disease_id, []), items)
            added += len({chunk["chunk_id"] for chunk in chunks[disease_id]} - before)
    await emit_tool_step(runtime.context, "retrieve_more", {"queries": [{"query": q, "disease_ids": ids} for q, ids in plans]}, f"thêm {added} đoạn sách")
    return {"chunks": chunks, "retrieval_attempts": attempts + 1, "outside_mentions": sorted(set(outside))}
