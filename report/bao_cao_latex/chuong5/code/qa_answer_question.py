async def answer_question(state: ChatState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    history = get_dialogue_history(state["messages"])[-HISTORY_MESSAGES:]

    image_lines: list[str] = []
    top_labels: list[str] = []
    if ctx.image_keys:
        image_lines, top_labels = await analyze_images(ctx)
        await emit_tool_step(
            ctx, "Phân tích ảnh", {"images": len(ctx.image_keys)}, "\n".join(image_lines) or "không phân tích được ảnh"
        )

    # chỉ gửi ảnh, không viết gì: tra theo nhãn máy đoán để vẫn có tài liệu tham khảo
    query = await rewrite_query(history, ctx) or " ".join(top_labels)
    evidence: list[dict[str, Any]] = []
    if query:
        evidence = await search_book(query)
        found = "\n".join(f"[{item['id']}] {item['title']} {item['pages']}" for item in evidence)
        await emit_tool_step(ctx, "Tra cứu tài liệu", {"query": query}, found or "không tìm thấy đoạn nào")

    system = ANSWER_SYSTEM.replace("{context}", build_answer_context(evidence, image_lines))
    write = get_stream_writer()
    parts: list[str] = []
    async for chunk in get_model(ctx.model or None).astream([SystemMessage(content=system), *history]):
        if chunk.text:
            parts.append(chunk.text)
            write({"type": "token", "text": chunk.text})
    text = keep_known_cites("".join(parts), {item["id"] for item in evidence})
    if not text:
        raise ValueError("model trả lời rỗng")
    # nguồn và câu miễn trừ do code thêm để luôn có, không phụ thuộc model
    content = "\n\n".join(part for part in (text, render_sources(text, evidence), DISCLAIMER) if part)
    return {"messages": [AIMessage(content=content)]}
