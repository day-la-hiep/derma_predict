-- Aggregate Encounter: lần khám là gốc; tổn thương, xét nghiệm, phiếu kết luận và ảnh chỉ sửa qua lần khám.
-- appointment_id / patient_profile_id / doctor_id là id mềm sang clinical và identity (không khoá ngoại xuyên service).
CREATE TABLE encounters (
    id                 VARCHAR(64) PRIMARY KEY,
    appointment_id     VARCHAR(64) NOT NULL,
    patient_profile_id VARCHAR(64) NOT NULL,
    doctor_id          VARCHAR(64),
    status             VARCHAR(8)  NOT NULL DEFAULT 'open',
    opened_at          TIMESTAMP WITH TIME ZONE NOT NULL,
    closed_at          TIMESTAMP WITH TIME ZONE,
    exam_input         TEXT,
    report_draft       TEXT,
    draft_updated_at   TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uq_encounters_appointment_id UNIQUE (appointment_id),
    CONSTRAINT ck_encounters_status_valid CHECK (status IN ('open', 'closed')),
    CONSTRAINT ck_encounters_closed_at_when_closed CHECK (status <> 'closed' OR closed_at IS NOT NULL)
);
CREATE INDEX ix_encounters_patient_profile_id ON encounters (patient_profile_id);
CREATE INDEX ix_encounters_doctor_id ON encounters (doctor_id);

-- cột danh sách (types, colors, ...) lưu mảng JSON các id thuật ngữ, ví dụ ["Lesion:plaque"]
CREATE TABLE exam_lesions (
    id           VARCHAR(64) PRIMARY KEY,
    encounter_id VARCHAR(64) NOT NULL REFERENCES encounters (id) ON DELETE CASCADE,
    sort_order   INTEGER     NOT NULL,
    types        TEXT NOT NULL DEFAULT '[]',
    colors       TEXT NOT NULL DEFAULT '[]',
    surfaces     TEXT NOT NULL DEFAULT '[]',
    scale        VARCHAR(16) NOT NULL DEFAULT 'unknown',
    shapes       TEXT NOT NULL DEFAULT '[]',
    borders      TEXT NOT NULL DEFAULT '[]',
    distribution TEXT NOT NULL DEFAULT '[]',
    sites        TEXT NOT NULL DEFAULT '[]',
    site_notes   TEXT NOT NULL DEFAULT '{}',
    length_cm    VARCHAR(32) NOT NULL DEFAULT '',
    width_cm     VARCHAR(32) NOT NULL DEFAULT '',
    diameter_cm  VARCHAR(32) NOT NULL DEFAULT '',
    lesion_count VARCHAR(32) NOT NULL DEFAULT '',
    palpation    TEXT NOT NULL DEFAULT '[]',
    depth        VARCHAR(64) NOT NULL DEFAULT '',
    other        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_exam_lesions_encounter_id ON exam_lesions (encounter_id);

CREATE TABLE test_results (
    id           VARCHAR(64) PRIMARY KEY,
    encounter_id VARCHAR(64) NOT NULL REFERENCES encounters (id) ON DELETE CASCADE,
    sort_order   INTEGER     NOT NULL,
    name         VARCHAR(255) NOT NULL DEFAULT '',
    specimen     VARCHAR(255) NOT NULL DEFAULT '',
    site         VARCHAR(255) NOT NULL DEFAULT '',
    test_date    VARCHAR(32)  NOT NULL DEFAULT '',
    result       VARCHAR(255) NOT NULL DEFAULT '',
    result_value VARCHAR(64)  NOT NULL DEFAULT '',
    unit         VARCHAR(64)  NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    findings     TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX ix_test_results_encounter_id ON test_results (encounter_id);

-- chỉ có khi bác sĩ chốt; mỗi lần khám tối đa một phiếu. Các mục kết luận là cột riêng để tra cứu được.
CREATE TABLE final_reports (
    id                 VARCHAR(64) PRIMARY KEY,
    encounter_id       VARCHAR(64) NOT NULL REFERENCES encounters (id) ON DELETE CASCADE,
    doctor_name        VARCHAR(255),
    diagnosis          TEXT NOT NULL,
    diagnosis_code     VARCHAR(64) NOT NULL,
    notes              TEXT NOT NULL DEFAULT '',
    is_reference_case  BOOLEAN NOT NULL DEFAULT FALSE,
    snapshot           TEXT,
    summary            TEXT NOT NULL DEFAULT '',
    stage              TEXT NOT NULL DEFAULT '',
    complications      TEXT NOT NULL DEFAULT '',
    differential       TEXT NOT NULL DEFAULT '',
    suggested_tests    TEXT NOT NULL DEFAULT '',
    local_treatment    TEXT NOT NULL DEFAULT '',
    systemic_treatment TEXT NOT NULL DEFAULT '',
    surgical_treatment TEXT NOT NULL DEFAULT '',
    follow_up          TEXT NOT NULL DEFAULT '',
    prognosis          TEXT NOT NULL DEFAULT '',
    prevention         TEXT NOT NULL DEFAULT '',
    created_at         TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT uq_final_reports_encounter_id UNIQUE (encounter_id)
);

CREATE TABLE patient_images (
    id              VARCHAR(64) PRIMARY KEY,
    final_report_id VARCHAR(64) NOT NULL REFERENCES final_reports (id) ON DELETE CASCADE,
    storage_key     VARCHAR(512) NOT NULL,
    file_name       VARCHAR(255) NOT NULL DEFAULT '',
    content_type    VARCHAR(128),
    body_site       VARCHAR(128) NOT NULL DEFAULT '',
    description     TEXT NOT NULL DEFAULT '',
    confirmed_label VARCHAR(128),
    captured_at     TIMESTAMP WITH TIME ZONE
);
CREATE INDEX ix_patient_images_final_report_id ON patient_images (final_report_id);
