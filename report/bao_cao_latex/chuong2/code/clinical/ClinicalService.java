package vn.derma.clinical.service;

public class ClinicalService {

    private final AppointmentRepository appointments;
    private final ClinicShiftRepository shifts;
    private final EncounterClient encounters;
    private final IdentityClient identity;
    private final AppointmentMapper mapper;
    private final AppointmentImageRepository images;
    private final AttachmentStore store;

    //  bệnh nhân

    @Transactional
    public AppointmentOutput book(String userId, BookAppointmentInput input) {
        // kiểm tra hồ sơ, khung giờ rồi tạo lịch hẹn
    }

    public List<SlotOutput> listSlots(LocalDate date) {
        // tính khung giờ trống từ ca làm việc
    }

    public List<AppointmentOutput> listMine(String userId) {
        // lấy lịch hẹn của bệnh nhân
    }

    @Transactional
    public AppointmentOutput cancelMine(String userId, String appointmentId, String reason) {
        // huỷ lịch hẹn của bệnh nhân kèm lý do
    }


    //  bác sĩ

    public List<DoctorAppointmentItemOutput> listForDoctor(String doctorId, Instant start, Instant end, String status) {
        // lấy lịch hẹn của bác sĩ theo bộ lọc
    }

    public DoctorAppointmentDetailOutput detail(String doctorId, String appointmentId) {
        // dựng chi tiết lịch hẹn cho bác sĩ
    }

    @Transactional
    public DoctorAppointmentDetailOutput cancelByDoctor(String doctorId, String appointmentId, String reason) {
        // bác sĩ huỷ lịch hẹn
    }

    @Transactional
    public DoctorAppointmentDetailOutput startEncounter(String doctorId, String appointmentId) {
        // mở encounter khi bắt đầu khám
    }


    //  encounter service gọi

    @Transactional
    public void complete(String appointmentId) {
        // đánh dấu lịch hẹn hoàn thành
    }

    //  lễ tân

    public List<DoctorAppointmentItemOutput> listForReception(Instant start, Instant end) {
        // lấy lịch hẹn cho lễ tân theo ngày
    }

    @Transactional
    public DoctorAppointmentItemOutput checkIn(String appointmentId) {
        // đánh dấu bệnh nhân đã đến
    }
}