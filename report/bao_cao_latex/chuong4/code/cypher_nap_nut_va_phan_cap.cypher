UNWIND $rows AS row
MERGE (n:BodySite {id: row.id})
ON CREATE SET n.name = row.name, n.name_en = row.name_en, n.disease_kind = row.disease_kind
SET n.synonyms = [s IN row.synonyms WHERE s <> n.name], n.standard_ids = row.standard_ids, n.source = row.source,
    n.icd10_source = row.icd10_source, n.icd10_match = row.icd10_match, n.aspect = row.aspect, n.organ = row.organ
RETURN count(n) AS n;

UNWIND $rows AS row
MATCH (a:BodySite {id: row.source}), (b:BodySite {id: row.target})
MERGE (a)-[r:PART_OF]->(b) SET r.nguon = row.nguon
RETURN count(r) AS n;
