package vn.derma.clinical.repository;

import java.util.List;
import java.util.Optional;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.clinical.entity.FinalReport;

public interface FinalReportRepository extends JpaRepository<FinalReport, String> {

    boolean existsByPatientProfileId(String patientProfileId);

    boolean existsByEncounterIdAndStatus(String encounterId, String status);

    Optional<FinalReport> findByEncounterId(String encounterId);

    List<FinalReport> findByDoctorIdAndStatusOrderByCreatedAtDesc(String doctorId, String status);

    List<FinalReport> findByPatientProfileIdAndStatusOrderByCreatedAtDesc(String patientProfileId, String status);

    /** Cũ trước để knowledge reindex theo trang ổn định. */
    List<FinalReport> findAllByOrderByCreatedAtAsc(Pageable pageable);
}
