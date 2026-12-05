def build_stages_draft(body: dict, disease_id: str, index: TermIndex) -> Draft:
    """Mục tiến triển: mỗi giai đoạn dựng như một biểu hiện (cùng luật `parts`), nối liền nhau bằng EVOLVES_TO."""
    stages = body.get("stages")
    if not isinstance(stages, list) or len(stages) < 2:
        raise ValueError("stages cần ít nhất hai giai đoạn")
    nodes = [Node(ref="disease", kind="Disease", term=disease_id)]
    edges: list[Edge] = []
    shared: dict[tuple[str, str], str] = {}  # cùng thuật ngữ ở nhiều giai đoạn (vd "bọng nước") dùng chung một node
    for number, stage in enumerate(stages):
        if not isinstance(stage, dict):
            raise ValueError("Mỗi giai đoạn cần là object có `parts`")
        stage_draft = build_graph_draft_from_llm_item(
            {"quote": body.get("quote", ""), "polarity": "present", "parts": stage.get("parts", [])}, disease_id, index)
        if not any(node.ref == "presentation" for node in stage_draft.nodes):
            raise ValueError("Mỗi giai đoạn cần LESION hoặc WITH_SYMPTOM")
        prefix = f"stage-{number}-"
        refs = {"disease": "disease"}
        for node in stage_draft.nodes:
            if node.ref == "disease":
                continue
            key = (node.kind, " ".join(node.term.lower().split()))
            if node.kind not in PATTERNS and key in shared:
                refs[node.ref] = shared[key]
                continue
            refs[node.ref] = prefix + node.ref
            if node.kind not in PATTERNS:
                shared[key] = refs[node.ref]
            nodes.append(node.model_copy(update={"ref": refs[node.ref]}))
        edges += [edge.model_copy(update={"source": refs[edge.source], "target": refs[edge.target]}) for edge in stage_draft.edges]
        if number:
            interval = stage.get("interval")
            edges.append(Edge(source=f"stage-{number - 1}-presentation", relation="EVOLVES_TO", target=f"{prefix}presentation",
                              properties={"interval": interval} if isinstance(interval, str) and interval else {}))
    return Draft(quote=body.get("quote", ""), nodes=nodes, edges=edges)
