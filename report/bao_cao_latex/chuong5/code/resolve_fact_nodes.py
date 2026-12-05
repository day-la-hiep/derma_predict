async def resolve_graph_values(facts: list[Fact]) -> None:
    # ...
    queries = [ValueQuery(role=SLOT_ROLES[fact.slot], text=fact.text[:120], text_en=fact.text_en[:120]) for fact in targets]
    result = await get_knowledge_client().resolve_values(ResolveValuesInput(items=queries))
    for fact, resolved in zip(targets, result.items, strict=True):
        fact.graph_id = resolved.graph_id
