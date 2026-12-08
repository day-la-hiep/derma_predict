package vn.derma.clinical.repository;

import java.util.List;
import java.util.Optional;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.clinical.entity.FinalReport;

public interface FinalReportRepository extends JpaRepository<FinalReport, String> {

    boolean existsByPatientProfileId(String patientProfileId);

    boolean existsByEncounterId(String encounterId);


    List<FinalReport> findByDoctorIdOrderByCreatedAtDesc(String doctorId);

    List<FinalReport> findByPatientProfileIdOrderByCreatedAtDesc(String patientProfileId);

    /** Cũ trước để knowledge reindex theo trang ổn định. */
    List<FinalReport> findAllByOrderByCreatedAtAsc(Pageable pageable);
}
