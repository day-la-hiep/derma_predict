async def extract_signals(
    ctx: AgentContext, patient_texts: list[str], known_lines: list[str], question: str, image_keys: list[str],
) -> tuple[list[Slot], list[Slot], list[str], list[CnnScore]]:
    # Ba nhánh song song: trích chữ ‖ mô tả ảnh ‖ CNN.
    text_task = run_or_default("extract_slots", extract_slots(ctx, patient_texts, known_lines, question), [])
    image_task = describe_images(image_keys)
    if image_keys:
        cnn_task = run_or_default("cnn", classify_images(image_keys, per_image=True, model_id=ctx.image_model), [])
    else:
        cnn_task = asyncio.sleep(0, [])  # không có ảnh: trả [] ngay để gather vẫn đủ 3 nhánh
    text_slots, (image_slots, image_issues), cnn_scores = await asyncio.gather(text_task, image_task, cnn_task)
    return text_slots, image_slots, image_issues, cnn_scores
