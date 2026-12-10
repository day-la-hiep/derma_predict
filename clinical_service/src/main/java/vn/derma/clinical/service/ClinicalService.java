package vn.derma.clinical.service;

import java.util.UUID;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentImageOutput;
import vn.derma.clinical.entity.AppointmentImage;
import vn.derma.clinical.repository.AppointmentImageRepository;
import lombok.AllArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

import java.time.temporal.ChronoUnit;
import java.util.concurrent.TimeUnit;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import vn.derma.clinical.client.EncounterClient;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.BookAppointmentInput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;
import vn.derma.clinical.dto.AppointmentDtos.SlotOutput;
import vn.derma.clinical.entity.Appointment;
import vn.derma.clinical.entity.ClinicShift;
import vn.derma.clinical.mapper.AppointmentMapper;
import vn.derma.clinical.repository.AppointmentRepository;
import vn.derma.clinical.repository.ClinicShiftRepository;

/** Nghiệp vụ lịch khám: bệnh nhân đặt lịch theo ca, lễ tân check-in, bác sĩ bắt đầu khám (mở lần khám ở encounter service). */
@Slf4j
@Service
@AllArgsConstructor
public class ClinicalService {

    /** Lịch còn giữ suất trong ca: huỷ / không đến thì trả suất. */
    private static final Set<String> HOLDS_SEAT = Set.of("requested", "confirmed", "checked_in", "in_progress", "done");
    public static final ZoneId CLINIC_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    private static final Set<String> IMAGE_TYPES = Set.of("image/jpeg", "image/png", "image/webp");
    private static final int IMAGE_MAX_BYTES = 10 * 1024 * 1024;
    private static final int MAX_IMAGES = 3;
    private static final Instant FAR_PAST = Instant.EPOCH;
    private static final Instant FAR_FUTURE = Instant.parse("9999-12-31T00:00:00Z");

    private final AppointmentRepository appointments;
    private final ClinicShiftRepository shifts;
    private final EncounterClient encounters;
    private final IdentityClient identity;
    private final AppointmentMapper mapper;
    private final AppointmentImageRepository images;
    private final AttachmentStore store;

    // ---------------------------------------------------------------- bệnh nhân

    @Transactional
    public AppointmentOutput book(String userId, BookAppointmentInput input) {
        ownProfile(userId, input.patientProfileId());
        IdentityClient.UserRef doctor = identity.getUser(input.doctorId()).filter(u -> "doctor".equals(u.role()))
                .orElseThrow(() -> AppException.notFound("bác sĩ"));
        if (!input.scheduledAt().isAfter(Instant.now())) {
            throw AppException.invalid("Thời gian hẹn phải ở tương lai.");
        }
        LocalTime time = LocalTime.ofInstant(input.scheduledAt(), CLINIC_ZONE);
        ClinicShift shift = shifts.findByActiveTrueOrderByStartTimeAsc().stream().filter(s -> s.startTime.equals(time)).findFirst()
                .orElseThrow(() -> AppException.invalid("Giờ hẹn phải là giờ bắt đầu của một ca khám."));
        // Hai người cùng đặt suất cuối có thể vượt giới hạn 1 suất: đồ án chấp nhận, muốn chặt thì khoá theo (bác sĩ, ca) trong transaction.
        long taken = appointments.countByDoctorIdAndStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(doctor.id(), HOLDS_SEAT,
                input.scheduledAt(), input.scheduledAt().plus(shift.durationMinutes, ChronoUnit.MINUTES));
        if (taken >= shift.capacity) {
            throw AppException.conflict("Ca này đã đủ " + shift.capacity + " suất, hãy chọn ca khác.");
        }
        Appointment appointment = new Appointment();
        appointment.patientProfileId = input.patientProfileId();
        appointment.doctorId = doctor.id();
        appointment.doctorName = doctor.fullName();
        appointment.scheduledAt = input.scheduledAt();
        appointment.reason = input.reason().trim();
        appointment.createdAt = Instant.now();
        appointments.save(appointment);
        return mapper.toOutput(appointment);
    }

    /** Các ca trong ngày `date` (giờ Việt Nam) kèm bác sĩ đã đủ suất; bệnh nhân chọn ca trước rồi chọn bác sĩ còn suất. */
    public List<SlotOutput> listSlots(LocalDate date) {
        Instant now = Instant.now();
        List<Appointment> held = appointments.findByStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(HOLDS_SEAT,
                date.atStartOfDay(CLINIC_ZONE).toInstant(), date.plusDays(1).atStartOfDay(CLINIC_ZONE).toInstant());
        return shifts.findByActiveTrueOrderByStartTimeAsc().stream().map(shift -> {
            Instant start = shift.startOn(date, CLINIC_ZONE);
            Instant end = shift.endOn(date, CLINIC_ZONE);
            // đếm theo khoảng của ca để lịch cũ đặt lệch giờ (ca 30 phút trước đây) vẫn tính vào ca chứa nó
            Map<String, Long> seatsByDoctor = held.stream().filter(a -> a.doctorId != null && !a.scheduledAt.isBefore(start) && a.scheduledAt.isBefore(end))
                    .collect(Collectors.groupingBy(a -> a.doctorId, Collectors.counting()));
            List<String> full = seatsByDoctor.entrySet().stream().filter(e -> e.getValue() >= shift.capacity).map(Map.Entry::getKey).sorted().toList();
            return new SlotOutput(start.toString(), end.toString(), shift.label(), !start.isAfter(now), full);
        }).toList();
    }

    public List<AppointmentOutput> listMine(String userId) {
        List<String> profileIds = identity.listProfilesOfUser(userId).stream().map(IdentityClient.ProfileDetail::id).toList();
        if (profileIds.isEmpty()) {
            return List.of();
        }
        return appointments.findByPatientProfileIdInOrderByScheduledAtDesc(profileIds).stream().map(mapper::toOutput).toList();
    }

    @Transactional
    public AppointmentOutput cancelMine(String userId, String appointmentId, String reason) {
        Appointment appointment = get(appointmentId);
        ownProfile(userId, appointment.patientProfileId);
        return cancel(appointment, reason);
    }

    /** Ảnh gửi thêm được đến khi bác sĩ bắt đầu khám; lưu MinIO trước, ghi DB lỗi thì file mồ côi (chưa có job dọn). */
    @Transactional
    public AppointmentImageOutput addImage(String userId, String appointmentId, String fileName, String contentType, byte[] data) {
        Appointment appointment = get(appointmentId);
        ownProfile(userId, appointment.patientProfileId);
        if (!"confirmed".equals(appointment.status) && !"checked_in".equals(appointment.status)) {
            throw AppException.conflict("Chỉ gửi thêm ảnh khi lịch hẹn chưa bắt đầu khám.");
        }
        if (contentType == null || !IMAGE_TYPES.contains(contentType)) {
            throw AppException.badRequest("Định dạng không hỗ trợ: " + contentType + " (chỉ nhận JPEG, PNG, WebP).");
        }
        if (data.length > IMAGE_MAX_BYTES) {
            throw AppException.badRequest("Ảnh vượt quá 10MB.");
        }
        if (images.countByAppointmentId(appointmentId) >= MAX_IMAGES) {
            throw AppException.invalid("Mỗi lịch hẹn gửi tối đa " + MAX_IMAGES + " ảnh.");
        }
        AppointmentImage image = new AppointmentImage();
        image.id = UUID.randomUUID().toString();
        image.appointmentId = appointmentId;
        image.fileName = fileName == null || fileName.isBlank() ? "anh-dat-lich" : fileName;
        image.contentType = contentType;
        image.storageKey = "appointment/" + appointmentId + "/" + image.id + "." + contentType.substring(contentType.indexOf('/') + 1);
        image.createdAt = Instant.now();
        store.put(image.storageKey, data, contentType);
        images.save(image);
        return mapper.toImage(image, store.presignedUrl(image.storageKey));
    }

    // ---------------------------------------------------------------- bác sĩ

    public List<DoctorAppointmentItemOutput> listForDoctor(String doctorId, Instant start, Instant end, String status) {
        List<Appointment> found = appointments.findForDoctor(doctorId, start == null ? FAR_PAST : start, end == null ? FAR_FUTURE : end, status);
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        return found.stream().map(a -> item(a, profiles.get(a.patientProfileId))).toList();
    }

    public DoctorAppointmentDetailOutput detail(String doctorId, String appointmentId) {
        return detailOf(doctorAppointment(doctorId, appointmentId));
    }

    @Transactional
    public DoctorAppointmentDetailOutput cancelByDoctor(String doctorId, String appointmentId, String reason) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        cancel(appointment, reason);
        return detailOf(appointment);
    }

    /** Mở lần khám ở encounter service rồi chuyển lịch sang in_progress; tiếp nhận lại dùng lần khám cũ (encounter trả lại id cũ). */
    @Transactional
    public DoctorAppointmentDetailOutput startEncounter(String doctorId, String appointmentId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        if (!"checked_in".equals(appointment.status) || !doctorId.equals(appointment.doctorId)) {
            throw AppException.conflict("Chỉ bắt đầu khám được lịch của bạn mà lễ tân đã check-in.");
        }
        if (appointment.encounterId == null) {
            appointment.encounterId = encounters.open(appointment.id, appointment.patientProfileId, doctorId);
        }
        appointment.status = "in_progress";
        appointments.save(appointment);
        return detailOf(appointment);
    }

    /** Bác sĩ bấm nhầm / cần khám người khác trước: đưa ca đang khám về "đã check-in", giữ giờ check-in nên STT không đổi. */
    @Transactional
    public DoctorAppointmentDetailOutput revertStart(String doctorId, String appointmentId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        // lần khám đã chốt thì lịch là done, nên in_progress nghĩa là lần khám còn mở
        if (!"in_progress".equals(appointment.status)) {
            throw AppException.conflict("Chỉ huỷ tiếp nhận được ca đang khám, chưa chốt kết luận.");
        }
        appointment.status = "checked_in";
        appointments.save(appointment);
        return detailOf(appointment);
    }

    // ---------------------------------------------------------------- encounter service gọi

    /** Encounter gọi trước khi lưu phiếu kết luận; gọi lại khi lịch đã done thì giữ nguyên để bác sĩ chốt lại được. */
    @Transactional
    public void complete(String appointmentId) {
        Appointment appointment = get(appointmentId);
        if ("done".equals(appointment.status)) {
            return;
        }
        if (!"in_progress".equals(appointment.status)) {
            throw AppException.conflict("Chỉ hoàn thành được lịch đang khám.");
        }
        appointment.status = "done";
        appointments.save(appointment);
    }

    // ---------------------------------------------------------------- lễ tân

    /** Mọi lịch trong khoảng [start, end) kèm thông tin hồ sơ; màn check-in tự lọc bỏ lịch chờ xác nhận / đã huỷ. */
    public List<DoctorAppointmentItemOutput> listForReception(Instant start, Instant end) {
        List<Appointment> found = appointments.findForReception(start, end);
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        // lễ tân không xem giả thuyết AI, dữ kiện dài hạn hay mô tả bệnh: chỉ thông tin hành chính
        return found.stream().map(a -> mapper.toItem(mapper.toOutput(a),
                patientDto(a.patientProfileId, profiles.get(a.patientProfileId), List.of()))).map(this::withoutReason).toList();
    }

    @Transactional
    public DoctorAppointmentItemOutput checkIn(String appointmentId) {
        Appointment appointment = get(appointmentId);
        if (!"confirmed".equals(appointment.status)) {
            throw AppException.conflict("Chỉ check-in được lịch đã hẹn (chưa check-in, chưa huỷ).");
        }
        if (!Instant.now().isBefore(shiftEnd(appointment, shifts.findByActiveTrueOrderByStartTimeAsc()))) {
            throw AppException.conflict("Ca khám đã kết thúc, lịch được tính là vắng. Hãy đặt lịch ca khác.");
        }
        appointment.status = "checked_in";
        appointment.checkedInAt = Instant.now();
        appointments.save(appointment);
        return receptionItem(appointment);
    }

    // không ai đánh dấu "vắng" bằng tay: hết ca mà lịch vẫn chưa check-in thì hệ thống tự chuyển, quét 5 phút một lần
    @Scheduled(fixedDelay = 5, timeUnit = TimeUnit.MINUTES)
    @Transactional
    public void markMissedShifts() {
        Instant now = Instant.now();
        List<ClinicShift> active = shifts.findByActiveTrueOrderByStartTimeAsc();
        List<Appointment> missed = appointments.findByStatusAndScheduledAtLessThan("confirmed", now).stream().filter(a -> !now.isBefore(shiftEnd(a, active))).toList();
        missed.forEach(a -> a.status = "no_show");
        appointments.saveAll(missed);
        if (!missed.isEmpty()) {
            log.info("Tự chuyển {} lịch quá ca chưa check-in sang no_show", missed.size());
        }
    }

    /** Giờ kết thúc của ca chứa giờ hẹn; lịch cũ lệch ca thì lấy ca bắt đầu gần nhất trước giờ hẹn, không có ca nào thì lấy giờ hẹn. */
    private static Instant shiftEnd(Appointment appointment, List<ClinicShift> active) {
        java.time.ZonedDateTime at = appointment.scheduledAt.atZone(CLINIC_ZONE);
        return active.stream().filter(s -> !s.startTime.isAfter(at.toLocalTime())).reduce((a, b) -> b)
                .map(s -> s.endOn(at.toLocalDate(), CLINIC_ZONE)).orElse(appointment.scheduledAt);
    }

    // ---------------------------------------------------------------- dữ kiện sức khoẻ (hồ sơ identity)

    /** `longTerm` rỗng khi người xem không được đọc dị ứng/tiền sử (lễ tân). */
    private PatientProfileDto patientDto(String profileId, IdentityClient.ProfileDetail profile, List<IdentityClient.ProfileFact> longTerm) {
        String allergies = longTermText(longTerm, "allergy"), history = longTermText(longTerm, "history");
        if (profile == null) {
            return new PatientProfileDto(profileId, "Bệnh nhân", "", "male", "self", null, allergies, history);
        }
        return mapper.toPatient(profile, allergies, history);
    }

    // ---------------------------------------------------------------- nội bộ

    private void ownProfile(String userId, String profileId) {
        identity.resolveProfile(userId, profileId).orElseThrow(() -> AppException.notFound("hồ sơ bệnh nhân"));
    }

    private Appointment get(String appointmentId) {
        return appointments.findById(appointmentId).orElseThrow(() -> AppException.notFound("lịch hẹn"));
    }

    private Appointment doctorAppointment(String doctorId, String appointmentId) {
        Appointment appointment = get(appointmentId);
        if (appointment.doctorId != null && !appointment.doctorId.equals(doctorId)) {
            throw AppException.forbidden("Lịch hẹn này do bác sĩ khác phụ trách.");
        }
        return appointment;
    }

    private AppointmentOutput cancel(Appointment appointment, String reason) {
        if (!"requested".equals(appointment.status) && !"confirmed".equals(appointment.status)) {
            throw AppException.conflict("Chỉ huỷ được lịch hẹn chưa bắt đầu khám.");
        }
        appointment.status = "cancelled";
        appointment.cancelReason = reason.trim();
        appointments.save(appointment);
        return mapper.toOutput(appointment);
    }

    private DoctorAppointmentItemOutput item(Appointment a, IdentityClient.ProfileDetail profile) {
        return mapper.toItem(mapper.toOutput(a), patientDto(a.patientProfileId, profile, profile == null ? List.of() : profile.longTermFacts()));
    }

    private DoctorAppointmentDetailOutput detailOf(Appointment a) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        List<IdentityClient.ProfileFact> longTerm = profile == null ? List.of() : profile.longTermFacts();
        List<AppointmentImageOutput> sent = images.findByAppointmentIdOrderByCreatedAtAsc(a.id).stream()
                .map(i -> mapper.toImage(i, store.presignedUrl(i.storageKey))).toList();
        return mapper.toDetail(item(a, profile), longTerm.stream().map(mapper::toLongTermFact).toList(), sent);
    }

    private DoctorAppointmentItemOutput receptionItem(Appointment a) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        return withoutReason(mapper.toItem(mapper.toOutput(a),
                patientDto(a.patientProfileId, profile, List.of())));
    }

    /** Mô tả bệnh là thông tin y tế, lễ tân không cần đọc. */
    private DoctorAppointmentItemOutput withoutReason(DoctorAppointmentItemOutput i) {
        return new DoctorAppointmentItemOutput(i.id(), i.patientProfileId(), i.doctorId(), i.doctorName(),
                i.scheduledAt(), i.status(), "", i.cancelReason(), i.createdAt(), i.encounterId(), i.patient(), i.checkedInAt());
    }

    private static String longTermText(List<IdentityClient.ProfileFact> facts, String type) {
        return facts.stream().filter(f -> type.equals(f.factType()))
                .map(f -> f.detail() == null || f.detail().isEmpty() ? f.label() : f.label() + " (" + f.detail() + ")").collect(Collectors.joining("; "));
    }
}
