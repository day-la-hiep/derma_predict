MATCH (g:Disease) WHERE g.id IN $disease_ids
MATCH (d:Disease)-[:IS_A*0..]->(g)
WITH DISTINCT d
MATCH (d)-[h:HAS_PRESENTATION]->(p:Presentation)
// ...
RETURN d.id AS disease_id, d.name AS name, presentations
