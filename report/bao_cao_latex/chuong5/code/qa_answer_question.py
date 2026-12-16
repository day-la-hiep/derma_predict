# trả lời một lượt hỏi: phân tích ảnh, tra tài liệu rồi sinh câu trả lời
async def answer_question(state: ChatState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    history = get_dialogue_history(state["messages"])[-HISTORY_MESSAGES:]
    # ...
    if ctx.image_keys:
        image_lines, top_labels = await analyze_images(ctx)
        # ...
    query = await rewrite_query(history, ctx)
    # chào hỏi, cảm ơn: trả lời luôn, không tra sách nên không gắn nguồn và câu miễn trừ
    if query == NO_LOOKUP and not ctx.image_keys:
        reply = await stream_answer(SMALL_TALK_SYSTEM, history, ctx)
        return {"messages": [AIMessage(content=reply)]}
    # chỉ gửi ảnh không kèm chữ thì tra theo nhãn của CNN
    if not query or query == NO_LOOKUP:
        query = " ".join(top_labels)
    evidence: list[dict[str, Any]] = []
    if query:
        evidence = await search_book(query)
        # ...
    template = DOCTOR_ANSWER_SYSTEM if ctx.audience == "doctor" else ANSWER_SYSTEM
    system = template.replace("{context}", build_answer_context(evidence, image_lines))
    answer = await stream_answer(system, history, ctx)
    # nguồn chỉ dành cho bác sĩ; bệnh nhân thì gỡ cả mã [E#] phòng khi model vẫn viết
    if ctx.audience == "doctor":
        text = keep_known_cites(answer, {item["id"] for item in evidence})
        parts = (text, render_sources(text, evidence), DISCLAIMER)
    else:
        parts = (CITE_RUN.sub("", answer).strip(), DISCLAIMER)
    content = "\n\n".join(part for part in parts if part)
    return {"messages": [AIMessage(content=content)]}
