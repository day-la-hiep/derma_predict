async def extract_unit_async(
    chunks: list[Chunk], diseases: dict[str, dict], index: TermIndex, call_llm_json: Callable[[str, str], Awaitable[Any]],
    *, subject: str | None = None,
) -> list[dict]:
    """Trích và kiểm dữ kiện từ một lô chunk (có thể nhiều mục); mục lỗi được gửi LLM sửa một lượt. Lô không nhắc bệnh nào thì trả []."""
    allowed = {disease_id: disease for disease_id, disease in diseases.items() if disease["disease_kind"] != "group"}
    # LLM chép nhầm ID khi danh sách dài: chỉ đưa vào prompt bệnh được nêu tên trong mục lục hoặc trong lô
    named = filter_named_diseases(allowed, chunks)
    if subject:
        others = [disease for disease_id, disease in named.items() if disease_id != subject]  # cho Contrast / IS_A
        allowed = {subject: allowed[subject]}
    else:
        if not named:
            return []  # lô không nhắc bệnh nào trong phạm vi (phần tổng quát, mục lục): không gọi LLM
        allowed, others = named, list(named.values())

    system = build_system_prompt()
    subject_info = allowed[subject] if subject else None
    vocabulary = build_vocabulary(list(index.terms.values()))
    payload = build_payload(subject_info, build_sections(chunks), others, vocabulary)
    chunk_by_id = {chunk.id: chunk for chunk in chunks}

    def validate(llm_output: object, scope: dict[str, Chunk]) -> list[dict]:
        return validate_llm_items(get_llm_items(llm_output), scope, allowed, subject, diseases, index)

    results = validate(await call_llm_json(system, canonical(payload)), chunk_by_id)
    invalid = [row for row in results if "error" in row]
    if not invalid:
        return results
    kept = [row for row in results if "error" not in row]

    # Lượt sửa chỉ thấy chunk chứa mục lỗi và các mục đã nhận của chunk đó: gửi cả lô thì LLM trích lại mục đã đúng thành bản trùng
    bad_chunk_ids = {row.get("chunk_id") for row in invalid}
    repair_chunks = chunks if None in bad_chunk_ids else [chunk for chunk in chunks if chunk.id in bad_chunk_ids]
    repair_scope = {chunk.id: chunk for chunk in repair_chunks}
    repair_payload = {
        **build_payload(subject_info, build_sections(repair_chunks), others, vocabulary),
        "accepted": [{"chunk_id": row["chunk_id"], "quote": row["quote"], "facts": describe_row(row)}
                     for row in kept if row["chunk_id"] in repair_scope],
        "invalid": invalid,
        "instruction": REPAIR_INSTRUCTION,
    }
    repaired = validate(await call_llm_json(system, canonical(repair_payload)), repair_scope)
    accepted_quotes = {" ".join(row["quote"].split()) for row in kept}
    fixed: list[dict] = []
    for row in repaired:
        quote = get_row_quote(row)
        if row.get("chunk_id") not in repair_scope or quote in accepted_quotes:
            logger.warning("Bỏ mục lượt sửa trả thêm (ngoài chunk lỗi hoặc trùng mục đã nhận): %s", quote[:80])
            continue
        fixed.append(row)
    fixed_quotes = {get_row_quote(row) for row in fixed}
    still_invalid = [row for row in invalid if get_row_quote(row) not in fixed_quotes]
    return kept + still_invalid + fixed
