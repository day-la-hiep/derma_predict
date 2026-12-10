async def rank_disease_candidates(neo: Neo4jClient, presentations: list[PatientPresentation]) -> CorePrediction:
    # ...
    best_by_disease: dict[str, DiseaseCandidate] = {}
    for presentation in presentations:
        resolved = [(component, resolve_component(component, index, ancestors)) for component in presentation.components]
        for row in rows:
            for evidence in row["evidence"]:
                if not is_citable_evidence(evidence):
                    continue
                match = match_graph_presentation(presentation.presentation_id, resolved, row, to_book_evidence(evidence))
                if match is None:
                    continue
                candidate = DiseaseCandidate(disease_id=row["disease_id"], name=row["name"], match=match, ancestor_ids=row["ancestor_ids"])
                prior = best_by_disease.get(candidate.disease_id)
                if prior is None or rank_candidate(candidate) < rank_candidate(prior):
                    best_by_disease[candidate.disease_id] = candidate
    top_candidates = sorted(best_by_disease.values(), key=rank_candidate)[:3]
    return CorePrediction(candidates=top_candidates)
