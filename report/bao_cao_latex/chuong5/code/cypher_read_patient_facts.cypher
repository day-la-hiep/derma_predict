MATCH (p:Patient {id: $pid})-[:HAS_PRESENTATION|HAS_TRIGGER*0..1]->(s)
MATCH (s)-[r]->(o)
WHERE type(r) IN $relations AND r.status IN $statuses
OPTIONAL MATCH (s:PtTriggerEvent)-[:RESULTS_IN]->(g:PtPresentation)<-[:HAS_PRESENTATION]-(p)
RETURN coalesce(g.id, CASE WHEN s:PtPresentation THEN s.id END) AS lesion_id,
       type(r) AS relation, properties(r) AS props, r.id AS fid,
       o.id AS graph_id, coalesce(o.name, '') AS graph_name
ORDER BY r.first_seen, r.id
