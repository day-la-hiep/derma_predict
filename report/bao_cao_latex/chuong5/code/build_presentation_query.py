def build_presentation_query(presentation: PatientPresentation) -> tuple[str, list[ExtractedEntity]]:
    vietnamese_words: list[str] = []
    english_words: list[str] = []
    entities: list[ExtractedEntity] = []
    for component in presentation.components:
        if not component.present:
            continue
        if component.text not in vietnamese_words:
            vietnamese_words.append(component.text)
        if component.text_en and component.text_en not in english_words:
            english_words.append(component.text_en)
        entities.append(ExtractedEntity(text=component.text_en or component.text, vi=component.text, type="symptom"))

    vietnamese = " ".join(vietnamese_words)
    english = " ".join(english_words)
    query = f"{vietnamese} / {english}" if english else vietnamese
    return query, entities
