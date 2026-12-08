package vn.derma.clinical.mapper;

import java.time.Instant;
import java.util.List;

import org.mapstruct.Mapper;
import org.mapstruct.Mapping;

import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.ClinicalFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.client.ConsultationClient.MessageInfo;
import vn.derma.clinical.dto.AppointmentDtos.IntakeFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;
import vn.derma.clinical.dto.AppointmentDtos.SourceMessageOutput;
import vn.derma.clinical.client.IdentityClient.ProfileDetail;
import vn.derma.clinical.model.PatientFact;
import vn.derma.clinical.entity.Appointment;
import vn.derma.clinical.entity.Encounter;

/** Ghép entity thành DTO lịch hẹn; các trường dẫn xuất (nhãn vùng, JSON) vẫn do service tính rồi truyền vào. */
@Mapper
public interface AppointmentMapper {

    @Mapping(target = "id", source = "appointment.id")
    @Mapping(target = "patientProfileId", source = "appointment.patientProfileId")
    @Mapping(target = "doctorId", source = "appointment.doctorId")
    @Mapping(target = "doctorName", source = "appointment.doctorName")
    @Mapping(target = "scheduledAt", source = "appointment.scheduledAt")
    @Mapping(target = "status", source = "appointment.status")
    @Mapping(target = "reason", source = "appointment.reason")
    @Mapping(target = "cancelReason", source = "appointment.cancelReason")
    @Mapping(target = "createdAt", source = "appointment.createdAt")
    @Mapping(target = "encounterId", source = "encounter.id")
    @Mapping(target = "checkedInAt", source = "appointment.checkedInAt")
    AppointmentOutput toOutput(Appointment appointment, Encounter encounter);

    @Mapping(target = ".", source = "appointment")
    @Mapping(target = "id", source = "appointment.id")
    DoctorAppointmentItemOutput toItem(AppointmentOutput appointment, PatientProfileDto patient);

    @Mapping(target = ".", source = "item")
    @Mapping(target = "intakeDisclaimer", expression = "java(vn.derma.clinical.dto.AppointmentDtos.AI_DISCLAIMER)")
    DoctorAppointmentDetailOutput toDetail(DoctorAppointmentItemOutput item, List<IntakeFactOutput> intakeFacts,
            List<ClinicalFactOutput> facts, List<ClinicalFactOutput> longTermFacts);

    @Mapping(target = "id", source = "fact.id")
    @Mapping(target = "templateLabel", source = "fact.label")
    @Mapping(target = "factType", source = "fact.factType")
    @Mapping(target = "detail", source = "fact.detail")
    @Mapping(target = "verifiedAt", source = "fact.verifiedAt")
    @Mapping(target = "createdAt", source = "fact.createdAt")
    @Mapping(target = "updatedAt", source = "fact.updatedAt")
    @Mapping(target = "sourceMessageIds", source = "sourceMessageIds")
    @Mapping(target = "sourceMessages", source = "sourceMessages")
    @Mapping(target = "present", source = "fact.present")
    @Mapping(target = "siteText", source = "fact.siteText")
    @Mapping(target = "onsetText", source = "fact.onsetText")
    @Mapping(target = "onsetAt", source = "fact.onsetAt")
    @Mapping(target = "lesionId", source = "fact.lesionId")
    @Mapping(target = "origin", source = "fact.origin")
    ClinicalFactOutput toFact(PatientFact fact, List<String> sourceMessageIds, List<SourceMessageOutput> sourceMessages);

    SourceMessageOutput toSourceMessage(MessageInfo message);

    @Mapping(target = "allergies", source = "allergies")
    @Mapping(target = "medicalHistory", source = "medicalHistory")
    PatientProfileDto toPatient(ProfileDetail profile, String allergies, String medicalHistory);

    default String toText(Instant value) {
        return value == null ? null : value.toString();
    }
}
