    lines = [f"Hôm nay: {datetime.now().astimezone():%d/%m/%Y}"]
    if question:
        lines += [f"Câu hệ thống vừa hỏi người bệnh: {question}", ""]
    known_text = "\n".join(f"- {item}" for item in known) or "(chưa có)"
    lines += ["Dữ kiện đã biết:\n" + known_text, ""]
    for number, message in enumerate(messages, 1):
        lines.append(f"[#{number}] {message}")

    prompt = EXTRACT_SLOTS + EXTRACT_PRESENTATIONS
    graph_values = render_graph_values(await get_graph_vocabulary())
    if graph_values:
        prompt += GRAPH_VALUES_TEXT.replace("{values}", graph_values)
    result = await invoke_structured_with_retry(ctx, Slots, [SystemMessage(content=prompt), HumanMessage(content="\n".join(lines))])

    slots: list[Slot] = []
    for slot in result.items:
        if slot.uncertain or not slot.text.strip():
            continue
        # ref ngoài phạm vi = model bịa số; giữ dữ kiện nhưng không gắn nguồn sai
        ref = slot.ref if 1 <= slot.ref <= len(messages) else 0
        slots.append(slot.model_copy(update={"source": "text", "ref": ref}))
    return slots
