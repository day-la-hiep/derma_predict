package vn.derma.clinical.entity;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

/** Ca khám trong ngày (giờ Việt Nam); mỗi bác sĩ nhận tối đa `capacity` lịch mỗi ca, thứ tự khám theo giờ check-in. */
@Entity
@Table(name = "clinic_shifts")
public class ClinicShift extends BaseEntity {

    @Column(name = "start_time", nullable = false)
    public LocalTime startTime;
    @Column(name = "duration_minutes", nullable = false)
    public int durationMinutes;
    @Column(nullable = false)
    public int capacity;
    /** Tắt ca thì không nhận lịch mới; lịch cũ vẫn giữ. */
    @Column(nullable = false)
    public boolean active = true;

    public Instant startOn(LocalDate date, ZoneId zone) {
        return date.atTime(startTime).atZone(zone).toInstant();
    }

    public Instant endOn(LocalDate date, ZoneId zone) {
        return date.atTime(startTime).plusMinutes(durationMinutes).atZone(zone).toInstant();
    }

    public String label() {
        return startTime + " – " + startTime.plusMinutes(durationMinutes);
    }
}
