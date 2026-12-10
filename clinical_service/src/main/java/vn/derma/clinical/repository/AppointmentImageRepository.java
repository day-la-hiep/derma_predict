package vn.derma.clinical.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.clinical.entity.AppointmentImage;

public interface AppointmentImageRepository extends JpaRepository<AppointmentImage, String> {

    List<AppointmentImage> findByAppointmentIdOrderByCreatedAtAsc(String appointmentId);

    long countByAppointmentId(String appointmentId);
}
