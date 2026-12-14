# chuyển biểu mẫu khám thành đầu vào để so khớp đồ thị
def build_prediction_input(form: DiagnosisInput) -> CorePredictionInput:
    # ...
    for lesion in form.lesions:
        parts: list[PatientComponent] = []
        fields: list[tuple[str, list[str], PresentationRole]] = [
            ("types", lesion.types, "LESION"),
            ("colors", lesion.colors, "COLOR"),
            ("surfaces", lesion.surfaces, "FEATURE"),
            ("shape", lesion.shape, "CONFIGURATION"),
            ("borders", lesion.borders, "FEATURE"),
            ("distribution", lesion.distribution, "DISTRIBUTION"),
            ("sites", lesion.sites, "SITE"),
            ("palpation", lesion.palpation, "FEATURE"),
        ]
        for field, values, role in fields:
            parts.extend(component(value, role, f"lesions.{lesion.id}.{field}.{i}") for i, value in enumerate(values))
        if parts:
            groups.append(PatientPresentation(presentation_id=lesion.id, components=parts))
    for value, symptom in form.symptoms.items.items():
        if symptom.state != "unknown":
            findings.append(component(value, "WITH_SYMPTOM", f"symptoms.items.{value}", symptom.state == "yes"))
    # ...
    return CorePredictionInput(presentations=groups, findings=findings, tests=[
        PatientTestResult(source_ref=f"tests.{test.id}", test_id=test.name, result=test.result.strip())
        for test in form.tests if test.name and test.result.strip()
    ])
