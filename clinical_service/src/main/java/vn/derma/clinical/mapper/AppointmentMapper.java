package vn.derma.clinical.mapper;

import java.time.Instant;
import java.util.List;

import org.mapstruct.Mapper;
import org.mapstruct.Mapping;

import vn.derma.clinical.dto.AppointmentDtos.AppointmentImageOutput;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.client.IdentityClient.ProfileFact;
import vn.derma.clinical.dto.AppointmentDtos.LongTermFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;
import vn.derma.clinical.client.IdentityClient.ProfileDetail;
import vn.derma.clinical.entity.Appointment;
import vn.derma.clinical.entity.AppointmentImage;

/** Ghép entity thành DTO lịch hẹn; các trường dẫn xuất (nhãn vùng, JSON) vẫn do service tính rồi truyền vào. */
@Mapper
public interface AppointmentMapper {

    AppointmentOutput toOutput(Appointment appointment);

    @Mapping(target = ".", source = "appointment")
    @Mapping(target = "id", source = "appointment.id")
    DoctorAppointmentItemOutput toItem(AppointmentOutput appointment, PatientProfileDto patient);

    @Mapping(target = ".", source = "item")
    DoctorAppointmentDetailOutput toDetail(DoctorAppointmentItemOutput item, List<LongTermFactOutput> longTermFacts, List<AppointmentImageOutput> images);

    AppointmentImageOutput toImage(AppointmentImage image, String url);

    @Mapping(target = "templateLabel", source = "label")
    LongTermFactOutput toLongTermFact(ProfileFact fact);

    @Mapping(target = "allergies", source = "allergies")
    @Mapping(target = "medicalHistory", source = "medicalHistory")
    PatientProfileDto toPatient(ProfileDetail profile, String allergies, String medicalHistory);

    default String toText(Instant value) {
        return value == null ? null : value.toString();
    }
}
