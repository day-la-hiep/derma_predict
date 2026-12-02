MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
// ...
MATCH (p)-[r]->(n)
// ...

MATCH (s:BodySite)-[:PART_OF*1..]->(a:BodySite)
RETURN s.id AS id, collect(DISTINCT a.id) AS ancestors;
