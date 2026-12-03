package vn.derma.clinical.repository;

import java.time.Instant;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import vn.derma.clinical.entity.Appointment;

public interface AppointmentRepository extends JpaRepository<Appointment, String> {

    /** Lịch hẹn còn hiệu lực của đợt (requested/confirmed/in_progress). */
    List<Appointment> findByEpisodeIdInAndStatusIn(java.util.Collection<String> episodeIds, java.util.Collection<String> statuses);

    List<Appointment> findByPatientProfileIdInOrderByScheduledAtDesc(java.util.Collection<String> profileIds);

    /**
     * Lịch của bác sĩ. `start`/`end` không nhận null (Postgres không suy được
     * kiểu của tham số timestamp null): người gọi truyền mốc rất xa thay cho "không giới hạn".
     */
    @Query("select a from Appointment a where a.doctorId = :doctorId and a.scheduledAt >= :start "
            + "and a.scheduledAt < :end and (:status is null or a.status = :status) order by a.scheduledAt asc")
    List<Appointment> findForDoctor(@Param("doctorId") String doctorId, @Param("start") Instant start, @Param("end") Instant end, @Param("status") String status);

    @Query("select a from Appointment a where a.scheduledAt >= :start and a.scheduledAt < :end "
            + "order by a.scheduledAt asc")
    List<Appointment> findForReception(@Param("start") Instant start, @Param("end") Instant end);

    List<Appointment> findByStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(java.util.Collection<String> statuses, Instant start, Instant end);

    long countByDoctorIdAndStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(String doctorId, java.util.Collection<String> statuses,
            Instant start, Instant end);

    List<Appointment> findByStatusAndScheduledAtLessThan(String status, Instant before);

    boolean existsByEpisodeIdAndStatusIn(String episodeId, java.util.Collection<String> statuses);
}
