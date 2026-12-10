#!/bin/sh
# Chép lần khám, phiếu kết luận, ảnh từ bảng cũ của database clinical sang database encounter, rồi ghi id lần khám lên lịch hẹn.
# Tổn thương / xét nghiệm tách từ JSON exam_input; các mục kết luận lấy từ report_output. Không xoá gì ở clinical.
# Chỉ cho DB có dữ liệu từ trước khi tách. Clinical V16 xoá bảng cũ, nên chạy clinical một lần với --spring.flyway.target=15 rồi mới chạy script.
# Cần: encounter_service đã chạy một lần với --spring.flyway.target=1 (script ghi cột exam_input, result_value, unit của V1; V2 mới đổi tên và chép sang test_parameters), database encounter còn rỗng. Lỗi giữa chừng: TRUNCATE encounters CASCADE ở encounter rồi chạy lại.
set -e
CONTAINER="${POSTGRES_CONTAINER:-derma-postgres}"

existing=$(docker exec "$CONTAINER" psql -U postgres -d encounter -tAc "SELECT count(*) FROM encounters")
if [ "$existing" != "0" ]; then
  echo "database encounter đã có $existing lần khám, bỏ qua."
  exit 0
fi

# $1: câu SELECT chạy ở clinical; $2: bảng(cột) nhận ở encounter
copy() {
  docker exec "$CONTAINER" psql -U postgres -d clinical -v ON_ERROR_STOP=1 -c "COPY ($1) TO STDOUT" \
    | docker exec -i "$CONTAINER" psql -U postgres -d encounter -v ON_ERROR_STOP=1 -c "COPY $2 FROM STDIN"
}

# giá trị JSON của một khoá; thiếu hoặc null thì dùng mặc định
arr() { echo "coalesce(nullif(v->'$1', 'null'::jsonb), '[]')::text"; }
txt() { echo "coalesce(v->>'$1', '$2')"; }

echo "==> encounters"
copy "SELECT e.id, e.appointment_id, e.patient_profile_id, e.doctor_id, e.status, e.opened_at, e.closed_at,
        (r.exam_input::jsonb - 'lesions' - 'tests')::text, r.report_output, r.updated_at
      FROM encounters e LEFT JOIN final_reports r ON r.encounter_id = e.id" \
  "encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at, exam_input, report_draft, draft_updated_at)"

echo "==> exam_lesions"
copy "SELECT gen_random_uuid()::text, r.encounter_id, (ord - 1)::int, $(arr types), $(arr colors), $(arr surfaces), $(txt scale unknown),
        $(arr shape), $(arr borders), $(arr distribution), $(arr sites), coalesce(nullif(v->'siteNotes', 'null'::jsonb), '{}')::text,
        $(txt length), $(txt width), $(txt diameter), $(txt count), $(arr palpation), $(txt depth), $(txt other)
      FROM final_reports r CROSS JOIN LATERAL jsonb_array_elements(coalesce(r.exam_input::jsonb->'lesions', '[]')) WITH ORDINALITY AS l(v, ord)
      WHERE r.encounter_id IS NOT NULL" \
  "exam_lesions (id, encounter_id, sort_order, types, colors, surfaces, scale, shapes, borders, distribution, sites, site_notes,
      length_cm, width_cm, diameter_cm, lesion_count, palpation, depth, other)"

echo "==> test_results"
copy "SELECT gen_random_uuid()::text, r.encounter_id, (ord - 1)::int, $(txt name), $(txt specimen), $(txt site), $(txt date), $(txt result),
        $(txt value), $(txt unit), $(txt description), $(arr findings)
      FROM final_reports r CROSS JOIN LATERAL jsonb_array_elements(coalesce(r.exam_input::jsonb->'tests', '[]')) WITH ORDINALITY AS t(v, ord)
      WHERE r.encounter_id IS NOT NULL" \
  "test_results (id, encounter_id, sort_order, name, specimen, site, test_date, result, result_value, unit, description, findings)"

echo "==> final_reports"
copy "SELECT r.id, r.encounter_id, r.doctor_name, r.diagnosis, r.diagnosis_code, r.notes, r.is_reference_case, r.snapshot,
        $(txt summary), $(txt stage), $(txt complications), $(txt differential), $(txt suggestedTests), $(txt localTreatment),
        $(txt systemicTreatment), $(txt surgicalTreatment), $(txt followUp), $(txt prognosis), $(txt prevention), r.created_at
      FROM final_reports r CROSS JOIN LATERAL (SELECT coalesce(r.report_output::jsonb #> '{conclusion,value,reportSections}', '{}') AS v) s
      WHERE r.status = 'final' AND r.encounter_id IS NOT NULL" \
  "final_reports (id, encounter_id, doctor_name, diagnosis, diagnosis_code, notes, is_reference_case, snapshot, summary, stage, complications,
      differential, suggested_tests, local_treatment, systemic_treatment, surgical_treatment, follow_up, prognosis, prevention, created_at)"

echo "==> patient_images"
copy "SELECT i.id, i.final_report_id, i.storage_key, i.file_name, i.content_type, i.body_site, i.description, i.confirmed_label, i.captured_at
      FROM patient_images i JOIN final_reports r ON r.id = i.final_report_id WHERE r.status = 'final' AND r.encounter_id IS NOT NULL" \
  "patient_images (id, final_report_id, storage_key, file_name, content_type, body_site, description, confirmed_label, captured_at)"

echo "==> appointments.encounter_id"
docker exec "$CONTAINER" psql -U postgres -d clinical -v ON_ERROR_STOP=1 -c \
  "UPDATE appointments a SET encounter_id = e.id FROM encounters e WHERE e.appointment_id = a.id AND a.encounter_id IS DISTINCT FROM e.id"

docker exec "$CONTAINER" psql -U postgres -d encounter -tAc \
  "SELECT 'encounter: ' || (SELECT count(*) FROM encounters) || ' lần khám, ' || (SELECT count(*) FROM exam_lesions) || ' tổn thương, '
     || (SELECT count(*) FROM test_results) || ' xét nghiệm, ' || (SELECT count(*) FROM final_reports) || ' phiếu kết luận'"
