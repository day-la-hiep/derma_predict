-- "exam_input" dễ nhầm với cả form khám; cột này chỉ giữ phần ghi nhận ngoài tổn thương và xét nghiệm.
ALTER TABLE encounters RENAME COLUMN exam_input TO clinical_notes;

-- Một xét nghiệm có thể có nhiều chỉ số (công thức máu...), mỗi chỉ số có giá trị, đơn vị, khoảng tham chiếu.
CREATE TABLE test_parameters (
    id              VARCHAR(64) PRIMARY KEY,
    test_result_id  VARCHAR(64) NOT NULL REFERENCES test_results (id) ON DELETE CASCADE,
    sort_order      INTEGER     NOT NULL,
    name            VARCHAR(255) NOT NULL DEFAULT '',
    result_value    VARCHAR(64)  NOT NULL DEFAULT '',
    unit            VARCHAR(64)  NOT NULL DEFAULT '',
    reference_range VARCHAR(64)  NOT NULL DEFAULT '',
    flag            VARCHAR(16)  NOT NULL DEFAULT '',
    CONSTRAINT ck_test_parameters_flag_valid CHECK (flag IN ('', 'low', 'high', 'abnormal'))
);
CREATE INDEX ix_test_parameters_test_result_id ON test_parameters (test_result_id);

-- Chép giá trị/đơn vị cũ thành chỉ số đầu tiên (không tên) rồi mới bỏ cột.
INSERT INTO test_parameters (id, test_result_id, sort_order, result_value, unit)
SELECT 'tp-' || id, id, 0, result_value, unit FROM test_results WHERE result_value <> '' OR unit <> '';
ALTER TABLE test_results DROP COLUMN result_value;
ALTER TABLE test_results DROP COLUMN unit;
