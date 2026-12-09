MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
WHERE coalesce(d.disease_kind, 'disease') = 'disease'
  AND coalesce(h.polarity, 'present') = 'present'
MATCH (p)-[r]->(n)
WHERE type(r) IN $relations
  AND coalesce(r.polarity, 'present') = 'present'
WITH d, h, p, collect({
  role: CASE WHEN type(r) = 'DESCRIPTOR'
             THEN coalesce($aspect_roles[n.aspect], 'FEATURE') ELSE type(r) END,
  relation: type(r), id: n.id, name: n.name, label: labels(n)[0], aspect: n.aspect,
  names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: [
    i IN range(0, size(coalesce(r.doan_trich, [])) - 1) |
    {title: r.sach[i], page: r.trang_goc[i], quote: r.doan_trich[i]}
  ]
}) AS components
RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
       size(coalesce(h.ngu_canh, [])) > 0 AS contextual, coalesce(h.incomplete, false) AS incomplete,
       coalesce(h.unmapped_terms, []) AS unmapped_terms, components, [
    i IN range(0, size(coalesce(h.doan_trich, [])) - 1) |
    {title: h.sach[i], page: h.trang_goc[i], quote: h.doan_trich[i]}
  ] AS evidence
ORDER BY disease_id, presentation_id
