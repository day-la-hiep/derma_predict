UNWIND $rows AS row
MERGE (n:DiseaseLesion {id: row.id})
ON CREATE SET n += row
ON MATCH SET n += row{.*, name: n.name};

UNWIND $rows AS row
MATCH (a:Disease {id: row.source})-[r:HAS_LESION]->(b:DiseaseLesion {id: row.target})
RETURN row.source AS source, row.target AS target, properties(r) AS props;

UNWIND $rows AS row
MATCH (a:Disease {id: row.source}), (b:DiseaseLesion {id: row.target})
MERGE (a)-[r:HAS_LESION]->(b)
SET r = row.properties;
