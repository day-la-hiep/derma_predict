async def load_presentation_rows(neo: Neo4jClient) -> list[dict[str, Any]]:
    return await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_LESION]->(p:DiseaseLesion)
        WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND {_PRESENT.format(rel="h")}
        MATCH (p)-[r]->(n)
        WHERE {_ROLE_FILTER} AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect({{role: {_ROLE_OF}, relation: type(r), id: n.id, name: n.name, label: labels(n)[0], aspect: n.aspect,
             names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: {_EVIDENCE.format(rel="r")}}}) AS components
        RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
               size(coalesce(h.ngu_canh, [])) > 0 AS contextual, coalesce(h.incomplete, false) AS incomplete,
               coalesce(h.unmapped_terms, []) AS unmapped_terms, components, {_EVIDENCE.format(rel="h")} AS evidence
        ORDER BY disease_id, presentation_id
        """,
        relations=list(_RELATIONS), aspect_roles=_ASPECT_ROLES,
    )
