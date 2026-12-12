package vn.derma.clinical.mapper;

public interface AppointmentMapper {

    // map lịch hẹn kèm bệnh nhân cho danh sách
    DoctorAppointmentItemOutput toItem(AppointmentOutput appointment, PatientProfileDto patient);

    @Mapping(target = ".", source = "item")
    // ghép chi tiết lịch hẹn gồm bệnh nhân, fact và ảnh
    DoctorAppointmentDetailOutput toDetail(DoctorAppointmentItemOutput item, List<LongTermFactOutput> longTermFacts, List<AppointmentImageOutput> images);
}