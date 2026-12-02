    def lookup(self, kind: str, alias: str) -> set[str]:
        """ID value theo loại: ID trực tiếp, rồi tên nguyên dấu, rồi tên bỏ dấu."""
        term = self.terms.get(alias)
        if term is not None:
            return {term.id} if term.kind == kind else set()
        return self.exact.get((kind, exact_key(alias))) or self.names.get((kind, normalize_name(alias)), set())

# ...

def suggest_terms(
    book: dict, values: Vocabulary, llm: LLMClient, catalog: list[dict], *, merge_translations: bool = True,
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
    qdrant = QdrantVectorClient.from_settings()
    query_texts = []
    for group in unmatched_groups:
        original_name = group["texts"][0]
        query_texts.extend([group["term_en"] or original_name, original_name])
    query_vectors = EmbeddingClient().embed_term_queries(query_texts)

    for position, group in enumerate(unmatched_groups):
        kind = group["kind"]
        lexical_rank = rank_lexical([*group["texts"], group["term_en"]], names_by_kind.get(kind, {}))
        semantic_ranks = []
        if catalog or ids_by_kind[kind]:
            condition = (
                FieldCondition(key="kinds", match=MatchValue(value=kind)) if catalog
                else HasIdCondition(has_id=ids_by_kind[kind])
            )
            kind_filter = Filter(must=condition)
            for vector in query_vectors[2 * position:2 * position + 2]:
                matches = qdrant.sync_client.query_points(
                    TERMS_COLLECTION, query=vector, query_filter=kind_filter, limit=5, with_payload=["key"],
                ).points
                semantic_ranks.append([str(point.payload["key"]) for point in matches if point.payload])
        ranked_keys = rrf([lexical_rank, *semantic_ranks])
        candidate_keys = [key for key in ranked_keys if key in rows][:5]
        # ...
