package vn.derma.encounter.entity;

import java.util.List;
import java.util.Map;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;

/** Một tổn thương bác sĩ mô tả khi khám; các danh sách là id thuật ngữ trong bộ từ vựng đóng (Lesion:, Descriptor:, BodySite:). */
@Entity
@Table(name = "exam_lesions")
public class ExamLesion extends BaseEntity {

    @ManyToOne(optional = false)
    @JoinColumn(name = "encounter_id")
    public Encounter encounter;
    @Column(name = "sort_order", nullable = false)
    public int sortOrder;
    @Convert(converter = JsonListConverter.class)
    public List<String> types = List.of();
    @Convert(converter = JsonListConverter.class)
    public List<String> colors = List.of();
    @Convert(converter = JsonListConverter.class)
    public List<String> surfaces = List.of();
    /** yes | no | unknown: có vảy hay không. */
    public String scale = "unknown";
    @Convert(converter = JsonListConverter.class)
    public List<String> shapes = List.of();
    @Convert(converter = JsonListConverter.class)
    public List<String> borders = List.of();
    @Convert(converter = JsonListConverter.class)
    public List<String> distribution = List.of();
    @Convert(converter = JsonListConverter.class)
    public List<String> sites = List.of();
    @Column(name = "site_notes")
    @Convert(converter = JsonMapConverter.class)
    public Map<String, Object> siteNotes = Map.of();
    @Column(name = "length_cm")
    public String length = "";
    @Column(name = "width_cm")
    public String width = "";
    @Column(name = "diameter_cm")
    public String diameter = "";
    @Column(name = "lesion_count")
    public String count = "";
    @Convert(converter = JsonListConverter.class)
    public List<String> palpation = List.of();
    public String depth = "";
    public String other = "";
}
