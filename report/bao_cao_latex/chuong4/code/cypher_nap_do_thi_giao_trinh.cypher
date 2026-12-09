UNWIND $rows AS row
MERGE (n:Presentation {id: row.id})
ON CREATE SET n += row
ON MATCH SET n += row{.*, name: n.name};

UNWIND $rows AS row
MATCH (a:Presentation {id: row.source})-[r:LESION]->(b:Lesion {id: row.target})
RETURN row.source AS source, row.target AS target, properties(r) AS props;

UNWIND $rows AS row
MATCH (a:Presentation {id: row.source}), (b:Lesion {id: row.target})
MERGE (a)-[r:LESION]->(b)
SET r = row.properties;
