package vn.derma.encounter.entity;

import java.util.ArrayList;
import java.util.List;

import jakarta.persistence.CascadeType;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;

/** Một kết quả cận lâm sàng bác sĩ ghi trong lần khám; `findings` là id thuật ngữ kết quả xét nghiệm. */
@Entity
@Table(name = "test_results")
public class TestResult extends BaseEntity {

    @ManyToOne(optional = false)
    @JoinColumn(name = "encounter_id")
    public Encounter encounter;
    @Column(name = "sort_order", nullable = false)
    public int sortOrder;
    public String name = "";
    public String specimen = "";
    public String site = "";
    @Column(name = "test_date")
    public String date = "";
    public String result = "";
    public String description = "";
    @Convert(converter = JsonListConverter.class)
    public List<String> findings = List.of();

    @OneToMany(mappedBy = "test", cascade = CascadeType.ALL, orphanRemoval = true)
    @OrderBy("sortOrder")
    public List<TestParameter> parameters = new ArrayList<>();

    public void addParameter(TestParameter parameter) {
        parameter.test = this;
        parameter.sortOrder = parameters.size();
        parameters.add(parameter);
    }
}
