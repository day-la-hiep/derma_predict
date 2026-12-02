UNWIND $labels AS pair
MATCH (n) WHERE pair.label IN labels(n)
RETURN pair.role AS role, n.id AS id, n.name AS name, [n.name, n.name_en] + coalesce(n.synonyms, []) AS names
