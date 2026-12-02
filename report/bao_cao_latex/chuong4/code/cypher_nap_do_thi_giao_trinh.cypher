UNWIND $rows AS row
MERGE (n:Presentation {id: row.id})
ON CREATE SET n += row
ON MATCH SET n += row{.*, name: n.name};

UNWIND $rows AS row
MATCH (a:Presentation {id: row.source})-[r:EVOLVES_TO]->(b:Presentation {id: row.target})
RETURN row.source AS source, row.target AS target, properties(r) AS props;

UNWIND $rows AS row
MATCH (a:Presentation {id: row.source}), (b:Presentation {id: row.target})
MERGE (a)-[r:EVOLVES_TO]->(b)
SET r = row.properties;
