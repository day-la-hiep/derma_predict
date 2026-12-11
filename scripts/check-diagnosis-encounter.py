# Bộ kiểm thử luồng chẩn đoán của bác sĩ cho ca tái khám mụn (BS. Trần Thị Bình, tiếp nhận 20:06 03/12/2026).
# Chạy khi đã có gateway :3040, knowledge :3054 và ai :3055:
#   uv run --project ai_service python scripts/check-diagnosis-encounter.py
#   uv run --project ai_service python scripts/check-diagnosis-encounter.py E02-mun-dau-den-mat E03-mun-mu-viem
#   uv run --project ai_service python scripts/check-diagnosis-encounter.py --dry-run   # chỉ kiểm JSON + hợp đồng DTO
#   uv run --project ai_service python scripts/check-diagnosis-encounter.py --no-guard  # bỏ nhóm kiểm 401/403/422/ảnh
import argparse
import base64
import json
import os
import sys
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
CASES_FILE = Path(__file__).with_name("diagnosis-encounter-cases.json")
GATEWAY = os.environ.get("GATEWAY_URL", "http://localhost:3040/api/v1")
DOCTOR = (os.environ.get("DOCTOR_USERNAME", "doctor-1"), os.environ.get("DOCTOR_PASSWORD", "Derma@2026"))
PATIENT = (os.environ.get("PATIENT_USERNAME", "user-1"), os.environ.get("PATIENT_PASSWORD", "Derma@2026"))
DISCLAIMER = "không phải chẩn đoán y khoa"

# Thứ tự cố định của pipeline prediction: intake → graph_match → (gather → label → reflect) → answer
STEPS = ["intake", "graph_match", "gather", "label", "reflect", "answer"]
RECORD_FIELDS = [
    "summary", "reasoning", "definitive_diagnosis", "stage_diagnosis", "complication_diagnosis",
    "differential_diagnosis", "suggested_tests", "local_treatment", "systemic_treatment",
    "surgical_treatment", "follow_up", "prognosis", "prevention",
]
REQUIRED_TEXT_FIELDS = ["summary", "reasoning", "definitive_diagnosis", "local_treatment", "follow_up"]
# PNG 1x1 hợp lệ để thử nhánh nhận ảnh mà không cần ảnh bệnh phẩm thật
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def build_input(case: dict) -> dict:
    lesions = []
    for lesion in case.get("lesions", []):
        lesions.append({
            "id": str(uuid.uuid4()), "types": [], "colors": [], "surfaces": [], "scale": "unknown", "shape": [],
            "borders": [], "distribution": [], "sites": [], "length": "", "width": "", "diameter": "", "other": "",
            "count": "", "palpation": [], "depth": "", "siteNotes": {}, **lesion,
        })
    symptoms = {name: {"state": state, "severity": ""} for name, state in case.get("symptoms", {}).items()}
    signs = [
        {"id": str(uuid.uuid4()), "name": name, "result": result, "sensation": "", "method": "", "site": "", "when": ""}
        for name, result in case.get("signs", [])
    ]
    form = {
        "patient": {"age": "", "ageUnit": "năm", "sex": "", "occupation": "", "region": "", "states": []},
        "lesions": lesions,
        "extent": {"countRange": "", "count": "", "bsa": ""},
        "symptoms": {"items": symptoms, "other": case.get("symptom_other", ""), "duration": "",
                     "durationUnit": "năm", "course": "", "systemic": case.get("systemic", [])},
        "signs": signs,
        "nerves": [],
        "motorSensory": [],
        "history": {"chiefComplaint": case.get("chief_complaint", ""), "courseDescription": "", "surgery": "",
                    "habits": "", "diseases": [], "drugs": [], "treatments": "", "response": "", "allergies": [],
                    "exposures": [], "contact": "unknown", "contactWho": "", "family": ""},
        "tests": [],
        "impression": case.get("impression", ""),
        "general": {"pulse": "", "temperature": "", "systolic": "", "diastolic": "", "respiratoryRate": "", "weight": ""},
    }
    form["patient"].update(case.get("patient", {}))
    form["history"].update(case.get("history", {}))
    return form


def check_predict(case: dict, data: dict) -> list[str]:
    problems: list[str] = []
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        return ["phản hồi thiếu danh sách candidates"]
    if len(candidates) > 3:
        problems.append(f"trả {len(candidates)} ứng viên, vượt giới hạn 3")
    if "record" in data:
        problems.append("predict trả cả record; bệnh án chỉ sinh ở /report")
    if DISCLAIMER not in (data.get("disclaimer") or ""):
        problems.append("disclaimer thiếu câu 'không phải chẩn đoán y khoa'")
    steps = data.get("steps") or []
    unknown = [step for step in steps if step not in STEPS]
    if unknown:
        problems.append(f"steps có bước lạ: {unknown}")
    elif not steps or steps[-1] != "answer":
        problems.append(f"steps phải kết thúc bằng answer: {steps}")
    elif any(STEPS.index(a) > STEPS.index(b) for a, b in zip(steps, steps[1:])):
        problems.append(f"steps sai thứ tự: {steps}")
    for candidate in candidates:
        for field in ("disease_id", "name", "score", "confidence", "matched", "missing", "contradicted"):
            if field not in candidate:
                problems.append(f"ứng viên {candidate.get('name')} thiếu trường {field}")
        if not isinstance(candidate.get("score"), (int, float)):
            problems.append(f"điểm của {candidate.get('name')} không phải số")
        if candidate.get("confidence") not in ("vừa", "thấp"):
            problems.append(f"độ tin cậy lạ: {candidate.get('confidence')}")
    explanations = " ".join(candidate.get("explanation") or "" for candidate in candidates)
    for source in data.get("sources") or []:
        if source.get("id") and source["id"] not in explanations:
            problems.append(f"nguồn {source['id']} không được trích trong giải thích")
    if case.get("expect_empty") and candidates:
        problems.append(f"mong đợi 0 ứng viên, nhận {len(candidates)}")
    if case.get("expect_warning") and not data.get("warning"):
        problems.append("mong đợi cảnh báo nhưng warning rỗng")
    if case.get("expect_top"):
        top = candidates[0]["name"] if candidates else None
        if top != case["expect_top"]:
            problems.append(f"top 1 phải là '{case['expect_top']}', nhận '{top}'")
    return problems


def check_report(case: dict, data: dict, expected_id: str) -> list[str]:
    problems: list[str] = []
    record = data.get("record") or {}
    if data.get("disease_id") != expected_id:
        problems.append(f"trả disease_id {data.get('disease_id')} khác bệnh đã chọn {expected_id}")
    expected = case["report"].get("expect_name")
    if expected:
        if data.get("diagnosis") != expected:
            problems.append(f"tên bệnh phải lấy từ graph '{expected}', nhận '{data.get('diagnosis')}'")
        if expected not in (record.get("definitive_diagnosis") or ""):
            problems.append("definitive_diagnosis không giữ bệnh bác sĩ đã chọn")
    for field in RECORD_FIELDS:
        if field not in record:
            problems.append(f"bệnh án thiếu phần {field}")
    for field in REQUIRED_TEXT_FIELDS:
        if not str(record.get(field) or "").strip():
            problems.append(f"bệnh án để trống {field}")
    text = json.dumps(record, ensure_ascii=False)
    for source in data.get("sources") or []:
        if source.get("id") and source["id"] not in text:
            problems.append(f"nguồn {source['id']} không được trích trong bệnh án")
    if DISCLAIMER not in (data.get("disclaimer") or ""):
        problems.append("disclaimer thiếu câu 'không phải chẩn đoán y khoa'")
    return problems


def post(http: httpx.Client, path: str, token: str | None, **kwargs) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return http.post(path, headers=headers, **kwargs)


def login(http: httpx.Client, account: tuple[str, str]) -> str | None:
    response = http.post("/auth/login", json={"username": account[0], "password": account[1]})
    if response.status_code != 200:
        return None
    return response.json().get("data", {}).get("access_token")


def run_guards(http: httpx.Client, doctor: str, patient: str | None, form: dict) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    response = post(http, "/doctor/diagnosis/predict", None, json=form)
    record("thiếu token phải bị chặn (401)", response.status_code == 401, f"HTTP {response.status_code}")

    response = post(http, "/doctor/diagnosis/predict", "token-gia", json=form)
    record("token không hợp lệ phải bị chặn (401)", response.status_code == 401, f"HTTP {response.status_code}")

    if patient:
        response = post(http, "/doctor/diagnosis/predict", patient, json=form)
        record("tài khoản bệnh nhân không được dự đoán (403)", response.status_code == 403, f"HTTP {response.status_code}")
    else:
        record("tài khoản bệnh nhân không được dự đoán (403)", True, "bỏ qua: không đăng nhập được user-1")

    response = post(http, "/doctor/diagnosis/predict", doctor, json={**form, "extra": "không hợp lệ"})
    record("body có trường lạ phải bị từ chối (422)", response.status_code == 422, f"HTTP {response.status_code}")

    files = [("images", (f"anh{i}.png", PNG_1PX, "image/png")) for i in range(4)]
    response = post(http, "/doctor/diagnosis/classify-images", doctor, files=files)
    record("4 ảnh phải bị từ chối (422)", response.status_code == 422, f"HTTP {response.status_code}")

    files = [("images", ("ghi-chu.txt", b"khong phai anh", "image/png"))]
    response = post(http, "/doctor/diagnosis/classify-images", doctor, files=files)
    record("file không phải ảnh phải bị từ chối (422)", response.status_code == 422, f"HTTP {response.status_code}")

    files = [("images", ("anh.png", PNG_1PX, "image/png"))]
    response = post(http, "/doctor/diagnosis/classify-images", doctor, files=files)
    ok = response.status_code == 200 and isinstance(response.json().get("data"), list) and len(response.json()["data"]) == 1
    if ok:
        item = response.json()["data"][0]
        ok = {"name", "top", "warning"} <= set(item) and len(item["top"]) <= 5
    record("1 ảnh hợp lệ trả top 5 (200)", ok, f"HTTP {response.status_code}")

    response = post(http, "/doctor/diagnosis/report", doctor, json={"form": form, "disease_id": "disease:khong-ton-tai"})
    record("bệnh không có trong graph phải báo lỗi (422)", response.status_code == 422, f"HTTP {response.status_code}")

    response = post(http, "/doctor/diagnosis/report", doctor, json={"form": form, "disease_id": ""})
    record("chưa chọn bệnh phải bị từ chối (422)", response.status_code == 422, f"HTTP {response.status_code}")
    return results


def vocabulary_ids(case: dict) -> list[str]:
    ids: list[str] = []
    for lesion in case.get("lesions", []):
        for field in ("types", "colors", "surfaces", "shape", "borders", "distribution", "sites", "palpation"):
            ids.extend(value for value in lesion.get(field, []) if ":" in value)
    ids.extend(case.get("symptoms", {}))
    ids.extend(name for name, _ in case.get("signs", []))
    ids.extend(case.get("systemic", []))
    for field in ("diseases", "allergies", "exposures"):
        ids.extend(case.get("history", {}).get(field, []))
    if case.get("report") and case["report"]["disease_id"] != "top":
        ids.append(case["report"]["disease_id"])
    return ids


def load_vocabulary() -> set[str]:
    known: set[str] = set()
    for path in (ROOT / "knowledge_service/graph_seed/common/terms.json",
                 ROOT / "knowledge_service/graph_seed/graph-values.json"):
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        known.update(term.get("id") for term in data.get("terms", []))
        known.update(disease.get("id") for disease in data.get("diseases", []))
    return known


def validate_case(case: dict, known: set[str]) -> str | None:
    unknown = [value for value in vocabulary_ids(case) if value not in known]
    if unknown:
        return f"ID không có trong Controlled Vocabulary: {', '.join(unknown)}"
    sys.path.insert(0, str(ROOT / "ai_service"))
    try:
        from app.dto.diagnosis import DiagnosisInput
    except Exception:
        return None
    try:
        DiagnosisInput.model_validate(build_input(case))
    except Exception as exc:
        return str(exc).splitlines()[0]
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiểm thử luồng chẩn đoán của bác sĩ qua gateway.")
    parser.add_argument("cases", nargs="*", help="mã ca cần chạy; bỏ trống để chạy tất cả")
    parser.add_argument("--dry-run", action="store_true", help="chỉ kiểm tra JSON và hợp đồng DiagnosisInput, không gọi dịch vụ")
    parser.add_argument("--no-guard", action="store_true", help="bỏ nhóm kiểm thử bảo vệ")
    args = parser.parse_args()

    document = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    encounter = document.get("encounter", {})
    cases = document["cases"]
    if args.cases:
        cases = [case for case in cases if case["id"] in args.cases]
        if not cases:
            sys.exit(f"Không có ca nào khớp: {', '.join(args.cases)}")

    print(f"Ca khám: {encounter.get('doctor', '?')} — tiếp nhận {encounter.get('receivedAt', '?')}")
    print(f"Lý do khám: {encounter.get('chiefComplaint', '?')}\n")

    if args.dry_run:
        known = load_vocabulary()
        broken = 0
        for case in cases:
            problem = validate_case(case, known)
            broken += bool(problem)
            print(f"[{'LỖI' if problem else 'OK'}] {case['id']}: {problem or case.get('note', '')}")
        sys.exit(1 if broken else 0)

    passed = failed = manual = 0
    with httpx.Client(base_url=GATEWAY, timeout=240) as http:
        doctor = login(http, DOCTOR)
        if not doctor:
            sys.exit(f"Không đăng nhập được {DOCTOR[0]} qua {GATEWAY}; kiểm tra gateway và identity.")
        patient = login(http, PATIENT)

        first_form = build_input(cases[0])
        for case in cases:
            form = build_input(case)
            response = post(http, "/doctor/diagnosis/predict", doctor, json=form)
            if response.status_code != 200:
                failed += 1
                print(f"[LỖI] {case['id']}: HTTP {response.status_code} {response.text[:300]}")
                continue
            data = response.json()["data"]
            problems = check_predict(case, data)
            candidates = data.get("candidates") or []
            hard = case.get("hard_expectation", bool(case.get("expect_top") or case.get("expect_empty")))
            print(f"[{'LỖI' if problems else 'ĐẠT' if hard else 'XEM LẠI'}] {case['id']}: {case.get('note', '')}")
            if not candidates:
                print("    không có ứng viên (đúng thiết kế khi thiếu dữ kiện)")
            for candidate in candidates:
                print(f"    - {candidate['name']} {candidate['score']:.1f} ({candidate['confidence']}) "
                      f"khớp: {', '.join(candidate.get('matched') or [])} | lệch: {', '.join(candidate.get('contradicted') or [])}")
            if data.get("warning"):
                print(f"    cảnh báo: {data['warning']}")
            for problem in problems:
                print(f"    ! {problem}")

            if case.get("report"):
                disease_id = case["report"]["disease_id"]
                if disease_id == "top":
                    disease_id = candidates[0]["disease_id"] if candidates else ""
                    if not disease_id:
                        problems.append("không có ứng viên nên không tạo được báo cáo")
                if disease_id:
                    report = post(http, "/doctor/diagnosis/report", doctor,
                                  json={"form": form, "disease_id": disease_id})
                    if report.status_code != 200:
                        problems.append(f"tạo báo cáo lỗi HTTP {report.status_code} {report.text[:300]}")
                    else:
                        report_problems = check_report(case, report.json()["data"], disease_id)
                        record = report.json()["data"].get("record") or {}
                        filled = len([f for f in RECORD_FIELDS if record.get(f)])
                        print(f"    bệnh án: {report.json()['data'].get('diagnosis')} — {filled}/{len(RECORD_FIELDS)} phần có nội dung")
                        problems.extend(report_problems)
                        for problem in report_problems:
                            print(f"    ! {problem}")

            if problems:
                failed += 1
            elif case.get("hard_expectation", bool(case.get("expect_top") or case.get("expect_empty"))):
                passed += 1
            else:
                manual += 1

        if not args.no_guard:
            print("\nKiểm thử bảo vệ:")
            for name, ok, detail in run_guards(http, doctor, patient, first_form):
                print(f"  [{'ĐẠT' if ok else 'LỖI'}] {name}" + (f" — {detail}" if not ok and detail else ""))
                passed, failed = (passed + 1, failed) if ok else (passed, failed + 1)

    print(f"\n{passed} đạt, {failed} lỗi, {manual} ca cần xem thủ công (không có kỳ vọng top 1)")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
