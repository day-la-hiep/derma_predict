package vn.derma.clinical.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.clinical.entity.ClinicShift;

public interface ClinicShiftRepository extends JpaRepository<ClinicShift, String> {

    List<ClinicShift> findByActiveTrueOrderByStartTimeAsc();
}
