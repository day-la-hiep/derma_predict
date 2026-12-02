MATCH (g:Disease) WHERE g.id IN $disease_ids
MATCH (d:Disease)-[:IS_A*0..]->(g)
WITH DISTINCT d
MATCH (d)-[h:HAS_PRESENTATION]->(p:Presentation)
WHERE coalesce(h.polarity, 'present') = 'present'
OPTIONAL MATCH (p)-[r]->(n)
WHERE type(r) IN $roles AND coalesce(r.polarity, 'present') = 'present'
WITH d, h, p, collect(DISTINCT CASE WHEN n IS NULL THEN NULL ELSE {role: type(r), graph_id: n.id, name: n.name} END) AS components,
     EXISTS { MATCH (p)-[:IN_CONTEXT]->() } AS contextual
ORDER BY d.id, p.id
WITH d, collect({presentation_id: p.id, name: p.name, contextual: contextual, components: components,
                 evidence: [i IN range(0, size(coalesce(h.doan_trich, [])) - 1) | {title: h.sach[i], page: h.trang_goc[i], quote: h.doan_trich[i]}]}) AS presentations
RETURN d.id AS disease_id, d.name AS name, presentations
