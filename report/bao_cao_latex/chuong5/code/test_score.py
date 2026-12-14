# cộng hoặc trừ điểm cho từng bệnh theo kết quả xét nghiệm, trả về danh sách cảnh báo
def apply_test_scores(candidates: list[DiseaseCandidate], tests: list[PatientTestResult],
                      rows: list[dict[str, Any]]) -> list[str]:
    # ...
            eligible = [row for row in matched if not str(row["when"]).strip() and "%" not in str(row["result"])
                        and row["polarity"] in ("supports", "rules_out")
                        and any(is_citable_evidence(item) for item in row["evidence"])]
            if not eligible or len({row["polarity"] for row in eligible}) != 1:
                warnings.append(f"{matched[0]['test_name']}: kết quả có điều kiện, dạng thống kê hoặc chứng cứ chưa rõ; chưa tính điểm.")
                continue
            row = eligible[0]
            weight = math.log((len(diseases) + 1) / (len(linked[test_id, exact_key(observation.result)]) + 1))
            signed_weight = round(weight if row["polarity"] == "supports" else -weight, 3)
            evidence = next(item for item in row["evidence"] if is_citable_evidence(item))
            candidate.test_scores.append(TestScore(
                test_id=test_id, source_ref=observation.source_ref, name=row["test_name"], result=observation.result,
                polarity=row["polarity"], weight=signed_weight, evidence=to_book_evidence(evidence),
            ))
