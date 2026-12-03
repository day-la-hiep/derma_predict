package vn.derma.identity.repository;

import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.identity.entity.Receptionist;

public interface ReceptionistRepository extends JpaRepository<Receptionist, String> {
}
