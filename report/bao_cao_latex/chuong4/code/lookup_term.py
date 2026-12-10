    def lookup(self, kind: str, alias: str) -> set[str]:
        """ID value theo loại: ID trực tiếp, rồi tên nguyên dấu."""
        term = self.terms.get(alias)
        if term is not None:
            return {term.id} if term.kind == kind else set()
        # v2 không tra tên bỏ dấu: "nóng" bỏ dấu trùng "nông", "lan" trùng "lần"…
        return self.exact.get((kind, exact_key(alias)), set())

# ...
def suggest_terms(
    book: dict, values: Vocabulary, llm: LLMClient, *, merge_translations: bool = True,
) -> list[dict]:
    # ...
    candidates = book["candidates"]
    if not any(item["status"] == "unresolved" and item.get("decision") != "rejected" for item in candidates):
        return []
    # ...
    asyncio.run(fill_english_names())
    # Các lần lặp của cùng một cách gọi có thể dùng chung kết quả tra cứu.
    unmatched_groups = collect_unresolved(candidates, merge_translations=merge_translations)
    # ...
    for position, group in enumerate(unmatched_groups):
        kind = group["kind"]
        lexical_rank = rank_lexical([*group["texts"], group["term_en"]], names_by_kind.get(kind, {}))
        semantic_ranks = []
        if ids_by_kind[kind]:
            kind_filter = Filter(must=HasIdCondition(has_id=ids_by_kind[kind]))
            for vector in query_vectors[2 * position:2 * position + 2]:
                matches = qdrant.sync_client.query_points(
                    TERMS_COLLECTION, query=vector, query_filter=kind_filter, limit=5, with_payload=["key"],
                ).points
                semantic_ranks.append([str(point.payload["key"]) for point in matches if point.payload])
        ranked_keys = rrf([lexical_rank, *semantic_ranks])
        candidate_keys = [key for key in ranked_keys if key in rows][:5]
