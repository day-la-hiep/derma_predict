MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND coalesce(h.polarity, 'present') = 'present'
MATCH (p)-[r]->(n)
WHERE type(r) IN $roles AND coalesce(r.polarity, 'present') = 'present'
WITH d, h, p, collect({role: type(r), id: n.id, name: n.name,
     names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: [i IN range(0, size(coalesce(r.doan_trich, [])) - 1) | {title: r.sach[i], page: r.trang_goc[i], quote: r.doan_trich[i]}]}) AS components
RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
       [(d)-[:IS_A*1..]->(a:Disease) | a.id] AS ancestor_ids,
       EXISTS { MATCH (p)-[:IN_CONTEXT]->() } AS contextual, components, [i IN range(0, size(coalesce(h.doan_trich, [])) - 1) | {title: h.sach[i], page: h.trang_goc[i], quote: h.doan_trich[i]}] AS evidence
ORDER BY disease_id, presentation_id
