"""Đề xuất value cho term chưa khớp bộ value, áp quyết định đã duyệt và đối chiếu lại candidate không gọi LLM."""
import asyncio
import difflib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import PART_KINDS, TermIndex, resolve_graph_candidate
from app.pipeline.standard_graph.prompt import TERM_EN_PROMPT
from app.pipeline.standard_graph.schema import Chunk, Draft, Edge, Node

logger = logging.getLogger(__name__)
ACTIONS = ("synonym", "new", "specialize", "compose", "reject")
PART_RELATIONS = {kind: rel for rel, kind in PART_KINDS.items()}


def get_cluster_key(kind: str, text: str, *, keep_accents: bool = False) -> str:
    """Tạo khóa để gom các cách gọi theo loại và chữ chuẩn hóa.

    Args:
        kind: Loại node value.
        text: Cách gọi trong sách hoặc tên tiếng Anh.
        keep_accents: Giữ dấu tiếng Việt khi tạo khóa.

    Returns:
        Chuỗi ghép loại với tên sau chuẩn hóa.
    """
    return f"{kind}|{exact_key(text) if keep_accents else normalize_name(text)}"


def collect_unresolved(candidates: list[dict], *, merge_translations: bool = True) -> list[dict]:
    """Gom các thuật ngữ chưa map được, cùng loại và trùng cách gọi hoặc tên Anh.

    Args:
        candidates: Danh sách mục staging có thể chứa status unresolved và danh sách thuật ngữ
            thiếu.
        merge_translations: Cho phép gom theo tên Anh và chữ bỏ dấu. Khi tắt, chỉ gom theo
            cùng loại và cách gọi nguyên dấu.

    Returns:
        Danh sách cụm gồm key, kind, texts, term_en, count và tối đa ba ví dụ, sắp theo số lượt
        xuất hiện giảm dần.
    """
    parent: dict[str, str] = {}

    def find(key: str) -> str:
        while parent.setdefault(key, key) != key:
            key = parent[key]
        return key

    mentions = []
    for cand in candidates:
        if cand.get("status") != "unresolved" or cand.get("decision") == "rejected":
            continue
        for item in cand["unresolved"]:
            keys = [get_cluster_key(item["kind"], item["text"], keep_accents=not merge_translations)]
            if merge_translations and item.get("term_en") and normalize_name(item["term_en"]):
                keys.append(get_cluster_key(item["kind"], item["term_en"]))
            for other in keys[1:]:
                parent[find(other)] = find(keys[0])
            mentions.append((keys[0], item, cand))
    clusters: dict[str, dict] = {}
    for key, item, cand in mentions:
        cluster = clusters.setdefault(find(key), {"kind": item["kind"], "texts": [], "term_en": "", "count": 0, "examples": []})
        cluster["key"] = find(key)
        cluster["count"] += 1
        if item["text"] not in cluster["texts"]:
            cluster["texts"].append(item["text"])
        cluster["term_en"] = cluster["term_en"] or item.get("term_en", "")
        if len(cluster["examples"]) < 3 and all(e["candidate_id"] != cand["id"] for e in cluster["examples"]):
            cluster["examples"].append({"candidate_id": cand["id"], "quote": cand["quote"], "disease_id": cand["source"]["disease_id"]})
    return sorted(clusters.values(), key=lambda c: (-c["count"], c["key"]))


def fill_term_en(candidates: list[dict], llm: LLMClient, batch: int = 50) -> int:
    """Điền tên tiếng Anh để hỗ trợ gom cụm và tra tên chuẩn.

    Args:
        candidates: Các mục staging. Hàm cập nhật term_en còn thiếu tại chỗ trong các mục
            unresolved.
        llm: Client trả JSON cho tác vụ tìm tên tiếng Anh.
        batch: Số cặp loại và cách gọi tối đa trong mỗi lượt gọi LLM.

    Returns:
        Số lượt điền term_en vào các mục chưa khớp.
    """
    async def call(system: str, payload: str) -> Any:
        return llm.complete_json(system, payload)

    return asyncio.run(fill_term_en_async(candidates, call, batch=batch, concurrency=1))


async def fill_term_en_async(
    candidates: list[dict], call_llm_json: Callable[[str, str], Awaitable[Any]], *, batch: int = 50, concurrency: int = 4,
) -> int:
    """Điền tên tiếng Anh cho nhiều lô thuật ngữ song song.

    Args:
        candidates: Kết quả staging được điền term_en tại chỗ.
        call_llm_json: Hàm async nhận system prompt và payload JSON.
        batch: Số cặp loại và cách gọi tối đa trong mỗi lô.
        concurrency: Số lô dịch tối đa chạy đồng thời.

    Returns:
        Số thuật ngữ được bổ sung term_en.
    """
    missing: dict[tuple[str, str], list[dict]] = defaultdict(list)
    examples: dict[tuple[str, str], str] = {}
    for cand in candidates:
        for item in cand.get("unresolved", []) if cand.get("status") == "unresolved" else []:
            if not str(item.get("term_en", "")).strip():
                missing[(item["kind"], item["text"])].append(item)
                examples.setdefault((item["kind"], item["text"]), cand["quote"])
    keys, filled = list(missing), 0
    gate = asyncio.Semaphore(concurrency)

    async def translate(i: int) -> Any:
        terms = [{"kind": k, "text": t, "example": examples[(k, t)]} for k, t in keys[i:i + batch]]
        try:
            async with gate:
                return await call_llm_json(TERM_EN_PROMPT, json.dumps({"terms": terms}, ensure_ascii=False))
        except LLMError as exc:
            logger.warning("Lô dịch term_en %d lỗi LLM, tra bằng chữ tiếng Việt: %s", i // batch + 1, exc)
            return None

    results = await asyncio.gather(*(translate(i) for i in range(0, len(keys), batch)))
    for raw in results:
        for row in raw.get("items", []) if isinstance(raw, dict) else []:
            term_en = str(row.get("term_en", "")).strip() if isinstance(row, dict) else ""
            for item in missing.get((row.get("kind", ""), row.get("text", "")), []) if term_en else []:
                item["term_en"] = term_en
                filled += 1
    return filled


def build_name_index(rows: list[dict]) -> dict[str, dict[str, set[str]]]:
    """Lập chỉ mục tên để tìm ứng viên theo chữ.

    Args:
        rows: Các dòng bộ value hoặc catalog, mỗi dòng có key, kinds, name và synonyms.

    Returns:
        Dict lồng từ loại đến tên chuẩn hóa rồi tới tập key của các dòng khớp.
    """
    out: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for row in rows:
        for kind in row["kinds"]:
            for name in (row["name"], *row["synonyms"]):
                if key := normalize_name(name):
                    out[kind][key].add(row["key"])
    return out


def rank_lexical(queries: list[str], names: dict[str, set[str]], limit: int = 5) -> list[str]:
    """Xếp hạng ứng viên theo tên, ưu tiên khớp chính xác trước fuzzy trong mỗi truy vấn.

    Args:
        queries: Các cách gọi cần tra.
        names: Dict từ tên chuẩn hóa đến tập key trong một loại.
        limit: Số key tối đa trả về.

    Returns:
        Danh sách key đã xếp hạng và bỏ trùng.
    """
    ranked: list[str] = []
    for query in filter(None, map(normalize_name, queries)):
        ranked += sorted(names.get(query, ()))
        for close in difflib.get_close_matches(query, names.keys(), n=limit, cutoff=0.75):
            ranked += sorted(names[close])
    return list(dict.fromkeys(ranked))[:limit]


def rrf(rankings: list[list[str]], k: int = 60) -> list[str]:
    """Gộp nhiều bảng xếp hạng bằng Reciprocal Rank Fusion.

    Args:
        rankings: Các danh sách key đã xếp hạng từ cao xuống thấp.
        k: Hằng số làm dịu mức ảnh hưởng của vị trí xếp hạng.

    Returns:
        Danh sách key duy nhất theo tổng điểm giảm dần, đồng điểm thì xếp theo key.
    """
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, ident in enumerate(ranking):
            scores[ident] += 1 / (k + rank + 1)
    return sorted(scores, key=lambda i: (-scores[i], i))


def check_suggestion(item: dict, index: TermIndex) -> str:
    """Kiểm điều kiện của một đề xuất trước khi áp dụng.

    Args:
        item: Đề xuất gồm kind, action và các trường tùy hành động như target, code, candidates
            hoặc compose.
        index: Chỉ mục bộ value hiện có để kiểm ID đích và thành phần được ghép.

    Returns:
        Chuỗi lỗi đầu tiên tìm thấy, hoặc chuỗi rỗng nếu hợp lệ.
    """
    action, kind = item.get("action"), item["kind"]
    offered = {c["id"] for c in item.get("candidates", [])}
    if action not in ACTIONS:
        return f"action phải là một trong {ACTIONS}"
    if action == "synonym" and (item.get("target") not in index.terms or index.terms[item["target"]].kind != kind):
        return "synonym cần target là value đang có cùng loại"
    if action in ("new", "specialize"):
        if not str(item.get("name_vi", "")).strip() or not str(item.get("name_en", "")).strip():
            return "value mới cần name_vi và name_en"
        if item.get("code") and item["code"] not in offered:
            return "code phải lấy từ danh sách candidates"
        if item.get("code") and item["code"] in index.terms:
            return f"code đã là value {index.terms[item['code']].kind} đang có, dùng synonym hoặc sửa kind"
        code = next((c for c in item.get("candidates", []) if c["id"] == item.get("code")), None)
        # LLM hay gắn mã của khái niệm gần nghĩa (Papule kèm mã Skin plaque); tên phải khớp mã thì build mới tra đúng
        if code and normalize_name(item["name_en"]) not in {normalize_name(n) for n in (code["name"], *code.get("synonyms", []))}:
            return f"name_en lệch với code ({code['name']})"
    if action == "specialize" and (kind != "BodySite" or index.terms.get(item.get("target", "")) is None
                                   or index.terms[item["target"]].kind != "BodySite"):
        return "specialize chỉ dùng cho BodySite, target là vị trí cha đang có"
    if action == "compose":
        parts = item.get("compose") or []
        if len(parts) < 2 or any(len(index.lookup(p.get("kind", ""), p.get("term", ""))) != 1 for p in parts):
            return "compose cần ít nhất hai {kind, term} khớp đúng một value đang có"
        if any(p["kind"] not in PART_RELATIONS for p in parts):
            return "compose chỉ ghép các thành phần của biểu hiện (tổn thương, màu, vị trí...)"
    return ""


def slugify(text: str) -> str:
    """Chuẩn hóa tên tiếng Anh để tạo phần tên của ID nội bộ.

    Args:
        text: Tên đầu vào.

    Returns:
        Chuỗi chữ thường và chữ số, các cụm ký tự khác được thay bằng dấu gạch dưới.
    """
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def apply_suggestions(terms: list[dict], suggestions: list[dict], index: TermIndex,
                      catalog: dict[str, dict], *, keep_accents: bool = False) -> tuple[dict[str, list[str]], list[str]]:
    """Áp dụng các đề xuất đã được duyệt.

    Args:
        terms: Các dòng vocabulary, được bổ sung value hoặc đồng nghĩa tại chỗ.
        suggestions: Các đề xuất, chỉ xử lý mục có accept.
        index: Chỉ mục bộ value trước khi áp dụng, dùng để kiểm đề xuất.
        catalog: Dict từ mã chuẩn đến dòng catalog có tên và nguồn.
        keep_accents: Giữ dấu khi lưu đồng nghĩa và chỉ dùng tên Anh gợi ý để tìm ứng viên.

    Returns:
        Cặp gồm dict ánh xạ khóa cụm compose sang các ID value và danh sách lỗi khi áp dụng.
    """
    by_id = {t["id"]: t for t in terms if "id" in t}
    added: dict[tuple[str, str], dict] = {}
    compose: dict[str, list[str]] = {}
    errors = []
    for item in suggestions:
        if not item.get("accept"):
            continue
        if error := check_suggestion(item, index):
            errors.append(f"{item['key']}: {error}")
            continue
        names: list[str] = list(dict.fromkeys(item["texts"]))
        if not keep_accents and item.get("term_en") and item["term_en"] not in names:
            names.append(item["term_en"])
        name_key = exact_key if keep_accents else normalize_name
        if item["action"] == "synonym":
            term = by_id[item["target"]]
            known = {name_key(n) for n in (term["name_vi"], term["name_en"], *term.get("synonyms", []))}
            term["synonyms"] = [*term.get("synonyms", []), *(n for n in names if name_key(n) not in known)]
        elif item["action"] in ("new", "specialize"):
            code = catalog.get(item.get("code") or "")
            # Hai cụm cùng mã chuẩn hoặc cùng tên tiếng Anh là một value: gộp đồng nghĩa thay vì tạo trùng
            keys = [(item["kind"], normalize_name(item["name_en"])), *([(item["kind"], code["id"])] if code else [])]
            term = next((added[k] for k in keys if k in added), None)
            if term is None:
                term = {"kind": item["kind"], "name_vi": item["name_vi"].strip(), "name_en": item["name_en"].strip(), "synonyms": []}
                if code:
                    term["match"] = {code["source"]: code["name"]}
                if not (code and code["source"] == "HPO" and item["kind"] in ("Symptom", "ClinicalSign", "SystemicFinding")):
                    term["id"] = f"{item['kind']}:{slugify(term['name_en'])}"  # triệu chứng khớp HPO thì build lấy mã HPO làm ID
                if item["action"] == "specialize":
                    term["parent"] = item["target"]
                terms.append(term)
            added.update(dict.fromkeys(keys, term))
            known = {name_key(n) for n in (term["name_vi"], term["name_en"], *term["synonyms"])}
            term["synonyms"] += [n for n in names if name_key(n) not in known]
        elif item["action"] == "compose":
            ids = [next(iter(index.lookup(p["kind"], p["term"]))) for p in item["compose"]]
            for text in item["texts"]:
                compose[get_cluster_key(item["kind"], text, keep_accents=keep_accents)] = ids
    return compose, errors


def split_composed(draft: Draft, compose: dict[str, list[str]], index: TermIndex, *, keep_accents: bool = False) -> Draft:
    """Thay thành phần biểu hiện ghép nhiều khái niệm bằng các node value riêng.

    Args:
        draft: Bản nháp có thể chứa node thành phần cần tách.
        compose: Dict từ khóa cụm đến danh sách ID value thành phần.
        index: Chỉ mục dùng để lấy loại node cho mỗi ID và chọn quan hệ tương ứng.
        keep_accents: Dùng khóa cụm nguyên dấu khi tìm thành phần cần tách.

    Returns:
        Draft giữ câu trích, với node và cạnh thành phần đã được thay ở những chỗ khớp quy tắc.
    """
    nodes, edges = list(draft.nodes), list(draft.edges)
    for node in draft.nodes:
        ids = compose.get(get_cluster_key(node.kind, node.term, keep_accents=keep_accents))
        edge = next((e for e in draft.edges if e.target == node.ref and e.relation in PART_KINDS), None)
        if not ids or edge is None:
            continue
        nodes.remove(node)
        edges.remove(edge)
        for i, ident in enumerate(ids):
            kind = index.terms[ident].kind
            nodes.append(Node(ref=f"{node.ref}-{i}", kind=kind, term=ident))
            relation = PART_RELATIONS[kind]
            edges.append(Edge(source=edge.source, relation=relation, target=f"{node.ref}-{i}",
                              properties=edge.properties if relation == "SITE" else {}))
    return Draft(quote=draft.quote, nodes=nodes, edges=edges)


def recheck_candidate(
    cand: dict, diseases: dict[str, dict], index: TermIndex, compose: dict[str, list[str]], *, keep_accents: bool = False,
    bindings: dict[str, str] | None = None,
) -> dict:
    """Đối chiếu lại bản nháp đã lưu sau khi cập nhật bộ value.

    Args:
        cand: Mục unresolved có source, quote và draft đã lưu từ bước extract.
        diseases: Dict dữ liệu node bệnh theo ID.
        index: Chỉ mục bộ value sau cập nhật.
        compose: Dict từ khóa cụm đến các ID value thành phần đã duyệt.
        keep_accents: Giữ dấu khi xác định cách gọi cần tách thành phần.
        bindings: Value người duyệt chọn riêng cho các cách gọi của tài liệu.

    Returns:
        Mục staging có status candidate, unresolved hoặc invalid. Bên gọi gán lại id và decision.
    """
    src = cand["source"]
    chunk = Chunk(id=src["chunk_id"], section_id="", title=src.get("section_title", ""), disease_id=src["disease_id"],
                  page=src["original_page"], original_page=src["original_page"], text=cand["quote"])
    base = {k: v for k, v in cand.items() if k not in ("status", "unresolved", "draft", "nodes", "edges", "error", "id", "decision")}
    try:
        draft = Draft.model_validate(cand["draft"])
        for node in draft.nodes:
            if bindings and (ident := bindings.get(get_cluster_key(node.kind, node.term, keep_accents=keep_accents))):
                node.term = ident
        draft = split_composed(draft, compose, index, keep_accents=keep_accents)
        item = resolve_graph_candidate(draft, chunk, diseases, index)
    except ValueError as exc:
        logger.warning("Candidate %s không còn hợp lệ khi đối chiếu lại: %s", cand["id"], exc)
        return {**base, "status": "invalid", "error": str(exc), "draft": cand["draft"]}
    if "unresolved" in item:
        return {**base, "status": "unresolved", "unresolved": item["unresolved"], "draft": item["draft"]}
    return {**base, "status": "candidate", "nodes": item["nodes"], "edges": item["edges"]}
