"""Gọi LLM trên chunk sách và kiểm kết quả theo schema core trước khi đưa vào staging."""
import asyncio
import json
import re
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from derma_shared.disease_concepts import exact_key, get_concept_table, normalize_name

from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_graph.schema import (
    ATOM_TYPES, CORE_RELATIONS, EDGE_FIELDS, NODE_FIELDS, PATTERNS, RELATIONS, SAME_TYPE_RELATIONS, SCHEMA_VERSION,
    Chunk, Draft, Edge, Node, PresentationDraft, Scope, Vocabulary,
)
from app.pipeline.standard_graph.prompt import build_payload, build_system_prompt, build_vocabulary

LLMJsonCall = Callable[[str, str], Any]


def canonical(value: Any) -> str:
    """Mã hóa JSON ổn định để dùng khi so sánh hoặc băm nội dung.

    Args:
        value: Dữ liệu có thể mã hóa JSON.

    Returns:
        Chuỗi JSON gọn, giữ Unicode và sắp xếp khóa.
    """
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class TermIndex:
    def __init__(self, vocabulary: Vocabulary) -> None:
        """Lập chỉ mục để tra value theo ID hoặc theo tên trong từng loại.

        Args:
            vocabulary: Bộ value chuẩn chứa ID, loại, tên và đồng nghĩa.

        Raises:
            ValueError: Nếu trùng ID, dùng tiền tố dành riêng hoặc sai loại.
        """
        self.terms = {term.id: term for term in vocabulary.terms}
        if len(self.terms) != len(vocabulary.terms) or any(
            term.kind not in ATOM_TYPES - {"Disease"} or term.id.startswith(("disease:", "pattern:"))
            for term in vocabulary.terms
        ):
            raise ValueError("Vocabulary có ID trùng, dùng tiền tố dành riêng hoặc sai loại")
        self.names: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.exact: dict[tuple[str, str], set[str]] = defaultdict(set)
        for term in vocabulary.terms:
            for name in (term.name_vi, term.name_en, *term.synonyms):
                self.names[term.kind, normalize_name(name)].add(term.id)
                self.exact[term.kind, exact_key(name)].add(term.id)

    def lookup(self, kind: str, alias: str) -> set[str]:
        """Tìm ID value theo loại, ưu tiên ID trực tiếp rồi tên nguyên dấu và tên bỏ dấu.

        Args:
            kind: Loại node cần tìm.
            alias: ID, tên tiếng Việt, tên tiếng Anh hoặc đồng nghĩa cần tra.

        Returns:
            Tập ID khớp ở mức ưu tiên đầu tiên có kết quả, hoặc tập rỗng.
        """
        term = self.terms.get(alias)
        if term is not None:
            return {term.id} if term.kind == kind else set()
        return self.exact.get((kind, exact_key(alias))) or self.names.get((kind, normalize_name(alias)), set())

    def node(self, ident: str) -> dict:
        """Tạo dữ liệu node từ một value đã tra được.

        Args:
            ident: ID có trong chỉ mục.

        Returns:
            Dict của value dùng trong candidate, lược trường match và parent.

        Raises:
            KeyError: Nếu chỉ mục không có ident.
        """
        # match/parent là dữ liệu của bảng value, không phải thuộc tính node trong candidate
        return self.terms[ident].model_dump(exclude={"match", "parent"})


def validate_scope(scope: Scope) -> dict[str, dict]:
    """Đối chiếu ID bệnh trong scope với bảng khái niệm dùng chung.

    Args:
        scope: Danh sách ID bệnh cần kiểm tra, bọc trong Scope.

    Returns:
        Dict từ ID bệnh đến dữ liệu node Disease.

    Raises:
        ValueError: Nếu ID sai hoặc trùng.
    """
    table = get_concept_table()
    nodes = {}
    for disease_id in scope.disease_ids:
        concept = table.get(disease_id)
        if concept is None or disease_id != f"disease:{concept.concept_id}":
            raise ValueError(f"Scope cần disease ID chuẩn: {disease_id}")
        nodes[disease_id] = {"id": disease_id, "kind": "Disease", "disease_kind": concept.kind,
                             "name_vi": concept.name_vi, "name_en": concept.name_en}
    if len(nodes) != len(scope.disease_ids):
        raise ValueError("Scope có disease ID trùng")
    return nodes



def _validate_pattern(
    kind: str, properties: dict, outgoing: Counter[str], child_criteria: int = 0,
) -> None:
    if kind == "Presentation" and not (outgoing["LESION"] or outgoing["WITH_SYMPTOM"]):
        raise ValueError("Presentation cần LESION hoặc WITH_SYMPTOM")
    if kind == "Context" and not (properties or outgoing["DEFINED_BY"]):
        raise ValueError("Context cần ít nhất một điều kiện")
    if kind == "Contrast" and outgoing["BETWEEN"] != 2:
        raise ValueError("Contrast cần hai bệnh")
    if kind == "TriggerPattern":
        if outgoing["EXPOSURE"] != 1 or not (outgoing["RESULTS_IN"] or outgoing["CHARACTERIZES"]):
            raise ValueError("TriggerPattern thiếu phơi nhiễm hoặc kết quả")
        if properties.get("effect") not in ("triggers", "aggravates", "relieves"):
            raise ValueError("TriggerPattern.effect không hợp lệ")
        low, high = properties.get("latency_min"), properties.get("latency_max")
        if low is not None or high is not None:
            if not properties.get("unit") or any(
                type(x) not in (int, float) or x < 0 for x in (low, high) if x is not None
            ) or (low is not None and high is not None and low > high):
                raise ValueError("Khoảng độ trễ không hợp lệ")
    if kind == "TestInterpretation" and (outgoing["OF_TEST"] != 1 or not outgoing["INDICATES"]):
        raise ValueError("TestInterpretation cần một xét nghiệm và kết luận")
    if kind == "CriteriaSet":
        variant = properties.get("kind")
        rule = str(properties.get("rule", ""))
        if variant not in ("diagnostic", "red_flag", "referral", "advice") or not properties.get("name"):
            raise ValueError("CriteriaSet cần kind và name")
        match = re.fullmatch(r"(required_all)(?: \+ min_of\(([1-9]\d*), optional\))?|min_of\(([1-9]\d*), optional\)", rule)
        if match is None:
            raise ValueError("CriteriaSet.rule cần required_all, min_of(N, optional) hoặc kết hợp cả hai")
        required, optional = outgoing["REQUIRES"] + child_criteria, outgoing["COUNTS_TOWARD"]
        threshold = int(match[2] or match[3] or "0")
        if bool(match[1]) != bool(required) or threshold > optional or bool(threshold) != bool(optional):
            raise ValueError("Rule của CriteriaSet không khớp số điều kiện")
        if not (outgoing["APPLIES_TO"] or outgoing["IMPLIES"] or outgoing["PART_OF"]):
            raise ValueError("CriteriaSet cần đích áp dụng, hệ quả hoặc bộ tiêu chí cha")


def _validate_edge(edge: Edge, types: dict[str, str]) -> None:
    endpoints = RELATIONS.get(edge.relation)
    if not endpoints or types.get(edge.source) not in endpoints[0] or types.get(edge.target) not in endpoints[1]:
        raise ValueError(f"Loại cạnh hoặc đầu mút không hợp lệ: {edge.relation}")
    if edge.relation in SAME_TYPE_RELATIONS and types[edge.source] != types[edge.target]:
        raise ValueError(f"{edge.relation} cần hai node cùng loại")
    if edge.source == edge.target:
        raise ValueError("Cạnh nối vào chính nó")
    if edge.properties.keys() - EDGE_FIELDS.get(edge.relation, set()):
        raise ValueError(f"Thuộc tính cạnh không hợp lệ: {edge.relation}")
    polarity = edge.properties.get("polarity")
    if edge.relation == "INDICATES" and polarity not in ("supports", "rules_out"):
        raise ValueError("INDICATES cần polarity supports hoặc rules_out")
    if edge.relation in ("HAS_PRESENTATION", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING") and polarity not in ("present", "absent"):
        raise ValueError(f"{edge.relation} cần polarity present hoặc absent")
    if edge.relation == "MORE_COMMON_IN" and edge.properties.get("aspect") not in ("onset", "prevalence"):
        raise ValueError("MORE_COMMON_IN cần aspect onset hoặc prevalence")


def resolve_graph_candidate(draft: Draft, chunk: Chunk, diseases: dict[str, dict], index: TermIndex) -> dict:
    """Kiểm bằng chứng và schema rồi chuyển ref tạm thành ID node.

    Args:
        draft: Bản nháp graph chứa câu trích, node và cạnh.
        chunk: Chunk gốc dùng để kiểm câu trích và bệnh chủ thể.
        diseases: Dict dữ liệu node bệnh theo ID trong phạm vi.
        index: Chỉ mục bộ value để tra ID cho các node thuật ngữ.

    Returns:
        Dict gồm quote và nodes/edges đã gán ID, hoặc quote, unresolved và draft khi còn thuật ngữ
        chưa khớp duy nhất.

    Raises:
        ValueError: Nếu draft không hợp lệ.
    """
    quote = " ".join(draft.quote.split())
    if quote not in chunk.text:
        raise ValueError("Đoạn dẫn không xuất hiện nguyên văn trong chunk")
    types = {n.ref: n.kind for n in draft.nodes}
    if len(types) != len(draft.nodes):
        raise ValueError("Ref thực thể bị trùng")

    connected: dict[str, set[str]] = defaultdict(set)
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    outgoing: dict[str, list[Edge]] = defaultdict(list)
    children: dict[str, list[str]] = defaultdict(list)
    seen_edges: set[tuple[str, str, str]] = set()
    for edge in draft.edges:
        _validate_edge(edge, types)
        endpoints = CORE_RELATIONS.get(edge.relation)
        if not endpoints or types[edge.source] not in endpoints[0] or types[edge.target] not in endpoints[1]:
            raise ValueError(f"Cạnh nằm ngoài schema core: {edge.relation}")
        key = (edge.source, edge.relation, edge.target)
        if key in seen_edges:
            raise ValueError("Cạnh bị trùng trong một candidate")
        seen_edges.add(key)
        connected[edge.source].add(edge.target)
        connected[edge.target].add(edge.source)
        outgoing[edge.source].append(edge)
        counts[edge.source][edge.relation] += 1
        if edge.relation == "PART_OF" and types[edge.source] == "CriteriaSet":
            children[edge.target].append(edge.source)

    resolved: dict[str, dict] = {}
    unresolved: list[dict] = []
    for node in draft.nodes:
        if node.kind in PATTERNS:
            if node.properties.keys() - NODE_FIELDS[node.kind] or node.term:
                raise ValueError(f"Thuộc tính pattern không hợp lệ: {node.kind}")
            _validate_pattern(node.kind, node.properties, counts[node.ref], len(children[node.ref]))
            if node.kind == "Contrast" and counts[node.ref]["ON_FEATURE"]:
                values = {edge.properties.get("value") for edge in outgoing[node.ref] if edge.relation == "BETWEEN"}
                if None in values or len(values) != 2:
                    raise ValueError("Contrast có đặc điểm so sánh cần hai value khác nhau")
                for edge in outgoing[node.ref]:
                    if edge.relation == "ON_FEATURE" and types[edge.target] == "Presentation":
                        if sum(counts[edge.target][rel] for rel in (
                            "LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM"
                        )) < 2:
                            raise ValueError("Presentation trong Contrast cần ít nhất hai thành phần")
        elif node.properties:
            raise ValueError("Thực thể nguyên tử dùng dữ liệu từ vocabulary")
        elif node.kind == "Disease":
            if node.term not in diseases:
                raise ValueError("Disease ID ngoài phạm vi")
            relations = {e.relation for e in draft.edges if node.ref in (e.source, e.target)}
            if diseases[node.term]["disease_kind"] == "group" and relations - {"IS_A", "FROM"}:
                raise ValueError("Node nhóm chỉ dùng cấu trúc phân cấp hoặc nguồn")
            if node.term != chunk.disease_id and any(
                rel not in {"BETWEEN", "IS_A", "COMPLICATION_OF", "ASSOCIATED_WITH", "PRECURSOR_OF", "FROM"}
                for rel in relations
            ):
                raise ValueError("Bệnh khác mục TOC chỉ xuất hiện trong quan hệ bệnh–bệnh hoặc Contrast")
            resolved[node.ref] = diseases[node.term]
        elif node.kind in ATOM_TYPES and node.term:
            matches = index.lookup(node.kind, node.term)
            if len(matches) != 1:
                unresolved.append({"ref": node.ref, "kind": node.kind, "text": node.term, "term_en": node.term_en,
                                   "matches": sorted(matches)})
            else:
                resolved[node.ref] = index.node(next(iter(matches)))
        else:
            raise ValueError(f"Loại hoặc tên thực thể không hợp lệ: {node.kind}")

    anchors = [ref for ref, node in resolved.items() if node["id"] == chunk.disease_id]
    if not anchors and "Disease" in types.values():
        raise ValueError("Quan hệ có bệnh phải nối với chủ thể của mục TOC")
    reached: set[str] = set()
    frontier = anchors[:] or [draft.nodes[0].ref]
    while frontier:
        ref = frontier.pop()
        if ref not in reached:
            reached.add(ref)
            frontier.extend(connected[ref] - reached)
    if reached != types.keys():
        raise ValueError("Candidate có thực thể tách khỏi bệnh của mục TOC")
    if len({n["id"] for n in resolved.values()}) != len(resolved):
        raise ValueError("Nhiều ref cùng một thực thể")
    if unresolved:
        return {"quote": quote, "unresolved": unresolved, "draft": draft.model_dump()}

    pending = {n.ref: n for n in draft.nodes if n.kind in PATTERNS}
    # Cạnh dẫn nguồn và liên kết giữa các pattern không đổi định danh của biểu hiện.
    identity_exclusions = {"FROM", "IS_A", "PART_OF", "EVOLVES_TO", "ALTERNATIVE_TO"}
    identity_edges = {ref: [e for e in outgoing[ref] if e.relation not in identity_exclusions] for ref in pending}
    while pending:
        ready = [ref for ref in pending if all(e.target in resolved for e in identity_edges[ref])
                 and all(child in resolved for child in children[ref])]
        if not ready:
            raise ValueError("Pattern tham chiếu vòng")
        for ref in ready:
            node = pending.pop(ref)
            components = sorted([
                canonical([e.relation, resolved[e.target]["id"], e.properties]) for e in identity_edges[ref]
            ] + [canonical(["CHILD_CRITERIA", resolved[child]["id"]]) for child in children[ref]])
            ident = sha(SCHEMA_VERSION, node.kind, canonical(node.properties), *components)
            payload = {("criteria_kind" if k == "kind" else k): v for k, v in node.properties.items()}
            if node.kind == "Presentation":
                # Caption mô tả các phần đã map. ID vẫn dựa trên cấu trúc.
                order = ("LESION", "COLOR", "CONFIGURATION", "DISTRIBUTION", "SITE", "WITH_SYMPTOM")
                labels = [
                    resolved[e.target].get("name_vi") or resolved[e.target]["name_en"]
                    for relation in order
                    for e in sorted(outgoing[ref], key=lambda item: resolved[item.target]["id"])
                    if e.relation == relation
                ]
                payload["label_vi"] = " · ".join(dict.fromkeys(labels))
            resolved[ref] = {"id": f"pattern:{ident}", "kind": node.kind, **payload}
    nodes = sorted(resolved.values(), key=lambda node: node["id"])
    if len({n["id"] for n in nodes}) != len(nodes):
        raise ValueError("Các pattern cùng cấu trúc và ngữ cảnh cần gộp")
    edges = sorted(({
        "source": resolved[e.source]["id"], "relation": e.relation,
        "target": resolved[e.target]["id"], "properties": e.properties,
    } for e in draft.edges), key=canonical)
    return {"quote": quote, "nodes": nodes, "edges": edges}


PART_KINDS = {rel: next(iter(RELATIONS[rel][1])) for rel in ("LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM")}
DISEASE_FINDINGS = {"SystemicFinding": "HAS_SYSTEMIC_FINDING", "ClinicalSign": "HAS_CLINICAL_SIGN"}


def get_vocab_kind(index: TermIndex, kind: str, term: str) -> str | None:
    """Xác định loại value cho thành phần của biểu hiện.

    Args:
        index: Chỉ mục dùng để tra value theo loại.
        kind: Loại LLM đề xuất.
        term: Tên hoặc ID value cần kiểm.

    Returns:
        Loại đề xuất nếu có kết quả tra, hoặc loại thay thế duy nhất khớp đúng một value. Trả None
        nếu chưa xác định được.
    """
    if index.lookup(kind, term):
        return kind
    kinds = [k for k in (*PART_KINDS.values(), *DISEASE_FINDINGS) if len(index.lookup(k, term)) == 1]
    return kinds[0] if len(kinds) == 1 else None


def build_graph_draft_from_llm_item(body: dict, disease_id: str, index: TermIndex) -> Draft:
    """Chuyển một mục LLM trả về thành bản nháp node và cạnh.

    Args:
        body: Mục chứa quote và parts hoặc nodes/edges, đã tách disease_id và chunk_id. Dạng
            nodes/edges có thể bị bỏ khóa polarity và properties tại chỗ.
        disease_id: ID bệnh chủ thể để dựng node Disease cho biểu hiện.
        index: Chỉ mục value dùng để kiểm loại của từng thành phần.

    Returns:
        Draft chứa node/cạnh và câu trích.

    Raises:
        ValueError: Nếu cấu trúc đầu vào không hợp lệ.
    """
    if "parts" not in body:
        polarity = body.pop("polarity", None)
        body.pop("properties", None)  # LLM hay chép `properties` của định dạng biểu hiện; Draft không có trường này
        draft = Draft.model_validate(body)
        if polarity is not None:
            for edge in draft.edges:
                if edge.relation in ("HAS_PRESENTATION", *DISEASE_FINDINGS.values()) and "polarity" not in edge.properties:
                    edge.properties["polarity"] = polarity
        return draft
    presentation = PresentationDraft.model_validate(body)
    parts, findings = [], []
    for part in presentation.parts:
        kind = get_vocab_kind(index, PART_KINDS[part.relation], part.term)
        if kind in DISEASE_FINDINGS:
            findings.append((DISEASE_FINDINGS[kind], kind, part.term, part.term_en))
        else:
            relation = next((r for r, k in PART_KINDS.items() if k == kind), part.relation)
            parts.append(part.model_copy(update={"relation": relation, "properties": part.properties if relation == "SITE" else {}}))
    keep = any(p.relation in ("LESION", "WITH_SYMPTOM") for p in parts)
    if not keep and not findings:
        raise ValueError("Presentation cần LESION hoặc WITH_SYMPTOM")
    draft = (presentation.model_copy(update={"parts": parts}).as_graph(disease_id) if keep
             else Draft.model_construct(quote=presentation.quote, nodes=[Node(ref="disease", kind="Disease", term=disease_id)], edges=[]))
    for i, (relation, kind, term, term_en) in enumerate(findings):
        draft.nodes.append(Node(ref=f"finding-{i}", kind=kind, term=term, term_en=term_en))
        draft.edges.append(Edge(source="disease", relation=relation, target=f"finding-{i}", properties={"polarity": presentation.polarity}))
    return Draft.model_validate(draft.model_dump())


def extract_unit(
    chunks: list[Chunk], diseases: dict[str, dict], index: TermIndex, call_llm_json: LLMJsonCall,
    *, context: str = "", subject: str | None = None,
) -> list[dict]:
    """Trích và kiểm dữ kiện từ một lô chunk liền nhau.

    Args:
        chunks: Lô chunk nguồn, mỗi chunk có ID và nội dung để đối chiếu câu trích.
        diseases: Dict bệnh trong phạm vi theo ID, dùng để tạo danh sách bệnh cho LLM.
        index: Chỉ mục bộ value chuẩn để tạo từ vựng prompt và tra node.
        call_llm_json: Hàm nhận system prompt và chuỗi JSON, trả dữ liệu đã giải mã.
        context: Đường dẫn mục lục, dùng cùng nội dung chunk để lọc bệnh.
        subject: ID bệnh chủ thể đã biết. Khi là None, LLM chọn từ danh sách bệnh đã lọc.

    Returns:
        Danh sách mục hợp lệ, chưa khớp value hoặc còn lỗi sau lượt sửa. Danh sách rỗng nếu lô
        không nhắc bệnh trong phạm vi hoặc LLM không trả mục nào.

    Raises:
        KeyError: Nếu subject được chỉ định nhưng nằm ngoài phạm vi bệnh được phép.
    """
    async def call(system: str, payload: str) -> Any:
        return call_llm_json(system, payload)

    return asyncio.run(extract_unit_async(chunks, diseases, index, call, context=context, subject=subject))


async def extract_unit_async(
    chunks: list[Chunk], diseases: dict[str, dict], index: TermIndex, call_llm_json: Callable[[str, str], Awaitable[Any]],
    *, context: str = "", subject: str | None = None,
) -> list[dict]:
    """Trích và kiểm dữ kiện từ một lô chunk liền nhau.

    Args:
        chunks: Lô chunk nguồn, mỗi chunk có ID và nội dung để đối chiếu câu trích.
        diseases: Dict bệnh trong phạm vi theo ID, dùng để tạo danh sách bệnh cho LLM.
        index: Chỉ mục bộ value chuẩn để tạo từ vựng prompt và tra node.
        call_llm_json: Hàm async nhận system prompt và chuỗi JSON, trả dữ liệu đã giải mã.
        context: Đường dẫn mục lục, dùng cùng nội dung chunk để lọc bệnh.
        subject: ID bệnh chủ thể đã biết. Khi là None, LLM chọn từ danh sách bệnh đã lọc.

    Returns:
        Danh sách mục hợp lệ, chưa khớp value hoặc còn lỗi sau lượt sửa. Danh sách rỗng nếu lô
        không nhắc bệnh trong phạm vi hoặc LLM không trả mục nào.

    Raises:
        KeyError: Nếu subject được chỉ định nhưng nằm ngoài phạm vi bệnh được phép.
    """
    by_id = {c.id: c for c in chunks}
    allowed = {k: d for k, d in diseases.items() if d["disease_kind"] != "group"}
    # LLM chép nhầm ID khi danh sách dài: chỉ đưa vào prompt bệnh được nêu tên trong mục lục hoặc trong lô
    grounding = f" {normalize_name(' '.join([context, *(c.text for c in chunks)]))} "

    def is_named(d: dict) -> bool:
        return any(f" {normalize_name(n)} " in grounding for n in (d["name_vi"], d["name_en"], *d.get("synonyms", [])) if normalize_name(n))

    if not subject:
        allowed = {k: d for k, d in allowed.items() if is_named(d)}
        if not allowed:
            return []  # lô không nhắc bệnh nào trong phạm vi (phần tổng quát, mục lục): không gọi LLM
    choices = [allowed[subject]] if subject else list(allowed.values())
    system = build_system_prompt()
    payload = build_payload(context, [{"chunk_id": c.id, "text": c.text} for c in chunks], choices,
                            build_vocabulary(list(index.terms.values())))

    def validate(items: object) -> list[dict]:
        results = []
        for data in items if isinstance(items, list) else []:
            chunk: Chunk | None = None
            disease_id = None
            try:
                if not isinstance(data, dict):
                    raise ValueError("Mục cần là object JSON")
                disease_id, chunk = data.get("disease_id"), by_id.get(str(data.get("chunk_id")))
                if chunk is None:
                    raise ValueError("chunk_id không thuộc lô")
                if not isinstance(disease_id, str) or disease_id not in allowed or (subject and disease_id != subject):
                    raise ValueError(f"disease_id {disease_id} ngoài danh sách `diseases` của lô")
                body = {k: v for k, v in data.items() if k not in ("disease_id", "chunk_id")}
                # Bệnh chủ thể do LLM chọn trở thành chủ thể của chunk khi kiểm (neo, bệnh khác chỉ trong quan hệ bệnh–bệnh)
                anchored = chunk.model_copy(update={"disease_id": disease_id})
                draft = build_graph_draft_from_llm_item(body, disease_id, index)
                item = {**resolve_graph_candidate(draft, anchored, diseases, index), "chunk_id": chunk.id, "disease_id": disease_id}
            except ValueError as exc:
                item = {"error": str(exc), "draft": data}
                if chunk is not None:
                    item["chunk_id"] = chunk.id
                if isinstance(disease_id, str) and disease_id in allowed:
                    item["disease_id"] = disease_id
            results.append(item)
        return results

    def items_of(raw: object) -> object:
        return raw.get("items") if isinstance(raw, dict) else raw

    results = validate(items_of(await call_llm_json(system, canonical(payload))))
    invalid = [row for row in results if "error" in row]
    if not invalid:
        return results
    # Một lượt sửa: gửi lại lỗi kiểm của từng mục; mục sửa được thay mục lỗi cùng câu trích
    repaired = validate(items_of(await call_llm_json(system, canonical({
        **payload, "instruction": "Sửa các mục lỗi bên dưới theo đúng quy tắc, giữ câu trích nguyên văn. Bỏ mục không có bằng chứng.",
        "invalid": invalid,
    }))))
    fixed = {row["quote"] for row in repaired if "quote" in row}
    kept = [row for row in results if "error" not in row or not isinstance(row["draft"], dict)
            or " ".join(str(row["draft"].get("quote", "")).split()) not in fixed]
    return kept + repaired

