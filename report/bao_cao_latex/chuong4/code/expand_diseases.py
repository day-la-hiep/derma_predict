async def expand_diseases(neo: Neo4jClient, body: ExpandDiseasesInput) -> list[GraphDiseaseProfile]:
    # Mở 1 bước quanh bệnh: mọi mẫu biểu hiện kèm thành phần và đoạn sách, làm nền cho bước suy luận.
    rows = await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
        WHERE d.id IN $disease_ids AND {_PRESENT.format(rel="h")}
        OPTIONAL MATCH (p)-[r]->(n)
        WHERE type(r) IN $roles AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect(DISTINCT CASE WHEN n IS NULL THEN NULL ELSE {{role: type(r), graph_id: n.id, name: n.name}} END) AS components,
             EXISTS {{ MATCH (p)-[:IN_CONTEXT]->() }} AS contextual
        ORDER BY d.id, p.id
        WITH d, collect({{presentation_id: p.id, name: p.name, contextual: contextual, components: components,
                         evidence: {_EVIDENCE.format(rel="h")}}}) AS presentations
        RETURN d.id AS disease_id, d.name AS name, presentations
        """,
        disease_ids=body.disease_ids, roles=list(_ROLES),
    )
    for row in rows:
        for presentation in row["presentations"]:
            presentation["evidence"] = [to_book_evidence(e) for e in presentation["evidence"] if is_citable_evidence(e)]
    return [GraphDiseaseProfile.model_validate(row) for row in rows]
