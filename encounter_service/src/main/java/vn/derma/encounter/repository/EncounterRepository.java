package vn.derma.encounter.repository;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import vn.derma.encounter.entity.Encounter;
import vn.derma.encounter.entity.FinalReport;

/** Repository duy nhất của aggregate: mọi thay đổi lưu qua Encounter; các truy vấn đọc phiếu kết luận cũng đặt ở đây. */
public interface EncounterRepository extends JpaRepository<Encounter, String> {

    Optional<Encounter> findByAppointmentId(String appointmentId);

    boolean existsByPatientProfileId(String patientProfileId);

    @Query("select r from FinalReport r join fetch r.encounter e where e.doctorId = :doctorId order by r.createdAt desc")
    List<FinalReport> findReportsByDoctor(@Param("doctorId") String doctorId);

    @Query("select r from FinalReport r join fetch r.encounter e where e.patientProfileId = :profileId order by r.createdAt desc")
    List<FinalReport> findReportsByPatient(@Param("profileId") String profileId);
}
