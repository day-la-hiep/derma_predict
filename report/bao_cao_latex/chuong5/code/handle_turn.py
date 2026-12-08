async def handle_turn(req: TurnRequest) -> None:
    # id DB của tin người dùng: nguồn của fact trích từ tin này trỏ đúng bảng `messages`
    input_ = {"messages": [HumanMessage(content=build_human_message_content(req), id=req.user_message_id)]}
    context = await build_context(req)
    # ...
    streamed_text: list[str] = []
    try:
        final_message = await stream_chat_graph(input_, base, context, req, streamed_text)
        answer = final_message.text if final_message is not None else ""
    # ...
    await finish_turn(
        req,
        {"type": "message.done", "content": answer, **base},
        content=answer,
        reasoning=context.reasoning_steps,
        context=context,
    )

# ...

async def finish_turn(
    req: TurnRequest,
    event: dict[str, Any],
    *,
    content: str,
    reasoning: list[dict[str, Any]] | None = None,
    context: AgentContext | None = None,
) -> None:
    """Lưu kết quả trước khi phát done để FE không mở lượt mới khi conversation vẫn giữ tin queued."""
    if context is not None:
        await save_turn_facts(context)
        await save_pending_link_facts(context)
        if context.turn_hypotheses or context.turn_images:
            await save_clinical_result(req, context)
    result = {
        "conversation_id": req.conversation_id,
        "content": content,
        "status": "done",
        "reasoning": reasoning or None,
    }
    try:
        await get_conversation_client().post_turn_result(req.message_id, result)
    except Exception:  # noqa: BLE001
        # tin assistant ở conversation vẫn `queued` tới khi quá hạn; FE đã nhận câu trả lời qua stream
        logger.error("Không gửi được kết quả turn %s về conversation", req.message_id, exc_info=True)
    await emit(req.conversation_id, event)
    await get_redis_client().add_stream_event(
        CONVERSATION_EVENTS_STREAM.format(conversation_id=req.conversation_id), STREAM_DONE_SENTINEL
    )
