# Chạy bộ ca thử của màn chẩn đoán bác sĩ qua gateway: uv run --project ai_service python scripts/check-diagnosis-flow.py [mã ca...]
import json
import os
import sys
import uuid
from pathlib import Path

import httpx

GATEWAY = os.environ.get("GATEWAY_URL", "http://localhost:3040/api/v1")
# tài khoản mẫu do migration identity tạo (CLAUDE.md mục 2), chỉ dùng cho môi trường dev
USERNAME = os.environ.get("DOCTOR_USERNAME", "doctor-1")
PASSWORD = os.environ.get("DOCTOR_PASSWORD", "Derma@2026")
CASES = Path(__file__).with_name("diagnosis-flow-cases.json")


def build_input(case: dict) -> dict:
    lesions = []
    for lesion in case.get("lesions", []):
        lesions.append({
            "id": str(uuid.uuid4()), "types": [], "colors": [], "surfaces": [], "scale": "unknown", "shape": [], "borders": [],
            "distribution": [], "sites": [], "length": "", "width": "", "diameter": "", "other": "", "count": "",
            "palpation": [], "depth": "", "siteNotes": {}, **lesion,
        })
    symptoms = {name: {"state": state, "severity": ""} for name, state in case.get("symptoms", {}).items()}
    signs = [{"id": str(uuid.uuid4()), "name": name, "result": result, "sensation": "", "method": "", "site": "", "when": ""}
             for name, result in case.get("signs", [])]
    return {
        "patient": {"age": "", "ageUnit": "năm", "sex": "", "occupation": "", "region": "", "states": []},
        "lesions": lesions,
        "extent": {"countRange": "", "count": "", "bsa": ""},
        "symptoms": {"items": symptoms, "other": "", "duration": "", "durationUnit": "năm", "course": "", "systemic": case.get("systemic", [])},
        "signs": signs, "nerves": [], "motorSensory": [],
        "history": {"chiefComplaint": case.get("chief_complaint", ""), "courseDescription": "", "surgery": "", "habits": "",
                    "diseases": [], "drugs": [], "treatments": "", "response": "", "allergies": [], "exposures": [],
                    "contact": "unknown", "contactWho": "", "family": ""},
        "tests": [],
        "impression": case.get("impression", ""),
        "general": {"pulse": "", "temperature": "", "systolic": "", "diastolic": "", "respiratoryRate": "", "weight": ""},
    }


def main() -> None:
    cases = json.loads(CASES.read_text())
    if sys.argv[1:]:
        cases = [case for case in cases if case["id"] in sys.argv[1:]]
    with httpx.Client(base_url=GATEWAY, timeout=240) as http:
        login = http.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
        login.raise_for_status()
        http.headers["Authorization"] = f"Bearer {login.json()['data']['access_token']}"
        passed = 0
        for case in cases:
            response = http.post("/doctor/diagnosis/suggest", json=build_input(case))
            if response.status_code != 200:
                print(f"[LỖI] {case['id']}: HTTP {response.status_code} {response.text[:200]}")
                continue
            data = response.json()["data"]
            names = [c["name"] for c in data["candidates"]]
            ok = case["expect_top"] is None or (names[:1] == [case["expect_top"]])
            passed += ok
            print(f"[{'ĐẠT' if ok else 'XEM LẠI'}] {case['id']}: {case['note']}")
            print(f"    mong đợi top 1: {case['expect_top'] or '(xem thủ công)'}")
            for c in data["candidates"]:
                print(f"    - {c['name']} {c['score']:.1f} ({c['confidence']}) khớp: {', '.join(c['matched'])} | lệch: {', '.join(c['contradicted'])}")
            record_text = json.dumps(data.get("record") or {}, ensure_ascii=False)
            print(f"    nguồn được trích: {[s['id'] for s in data.get('sources', [])]} | bệnh án có [E..]: {'[E' in record_text}")
            if data.get("warning"):
                print(f"    cảnh báo: {data['warning']}")
        print(f"\n{passed}/{len(cases)} ca đạt (ca không có mong đợi top 1 tính là đạt, cần xem thủ công)")


main()
