package vn.derma.encounter.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;

/** Một chỉ số của xét nghiệm; `flag` do bác sĩ đánh dấu so với khoảng tham chiếu (low | high | abnormal, rỗng = bình thường). */
@Entity
@Table(name = "test_parameters")
public class TestParameter extends BaseEntity {

    @ManyToOne(optional = false)
    @JoinColumn(name = "test_result_id")
    public TestResult test;
    @Column(name = "sort_order", nullable = false)
    public int sortOrder;
    public String name = "";
    @Column(name = "result_value")
    public String value = "";
    public String unit = "";
    @Column(name = "reference_range")
    public String referenceRange = "";
    public String flag = "";
}
