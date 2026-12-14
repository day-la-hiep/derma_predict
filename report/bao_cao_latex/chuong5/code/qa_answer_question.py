# trả lời một lượt hỏi: phân tích ảnh, tra tài liệu rồi sinh câu trả lời
async def answer_question(state: ChatState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    history = get_dialogue_history(state["messages"])[-HISTORY_MESSAGES:]
    # ...
    if ctx.image_keys:
        image_lines, top_labels = await analyze_images(ctx)
        # ...
    # chỉ gửi ảnh không kèm chữ thì tra theo nhãn của CNN
    query = await rewrite_query(history, ctx) or " ".join(top_labels)
    evidence: list[dict[str, Any]] = []
    if query:
        evidence = await search_book(query)
        # ...
    system = ANSWER_SYSTEM.replace("{context}", build_answer_context(evidence, image_lines))
    write = get_stream_writer()
    parts: list[str] = []
    async for chunk in get_model(ctx.model or None).astream([SystemMessage(content=system), *history]):
        if chunk.text:
            parts.append(chunk.text)
            write({"type": "token", "text": chunk.text})
    text = keep_known_cites("".join(parts), {item["id"] for item in evidence})
    # ...
    return {"messages": [AIMessage(content=content)]}
