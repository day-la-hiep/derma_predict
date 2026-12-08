package vn.derma.clinical.service;

import lombok.AllArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.util.concurrent.CompletableFuture;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import java.time.temporal.ChronoUnit;
import java.util.concurrent.TimeUnit;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import vn.derma.clinical.client.AiClient;
import vn.derma.clinical.client.ConsultationClient;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.BookAppointmentInput;
import vn.derma.clinical.dto.AppointmentDtos.ClinicalFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.dto.AppointmentDtos.FileDto;
import vn.derma.clinical.dto.AppointmentDtos.IntakeFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;
import vn.derma.clinical.dto.AppointmentDtos.SlotOutput;
import vn.derma.clinical.dto.AppointmentDtos.SourceMessageOutput;
import vn.derma.clinical.entity.Appointment;
import vn.derma.clinical.model.PatientFact;
import vn.derma.clinical.entity.Encounter;
import vn.derma.clinical.mapper.AppointmentMapper;
import vn.derma.clinical.repository.AppointmentRepository;
import vn.derma.clinical.repository.EncounterRepository;

/** Đặt lịch khám (chọn bác sĩ + mô tả), bác sĩ xác nhận, lễ tân check-in, bác sĩ bắt đầu khám. */
@Slf4j
@Service
@AllArgsConstructor
public class AppointmentService {

    /** Lịch còn giữ suất trong ca: huỷ / không đến thì trả suất. */
    private static final Set<String> HOLDS_SEAT = Set.of("requested", "confirmed", "checked_in", "in_progress", "done");
    public static final ZoneId CLINIC_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    /** Ca khám 2 giờ theo giờ Việt Nam (giờ bắt đầu); đặt lịch giữ một suất trong ca, thứ tự khám theo giờ check-in. */
    public static final List<LocalTime> SHIFT_STARTS = List.of(LocalTime.of(8, 0), LocalTime.of(10, 0), LocalTime.of(13, 30), LocalTime.of(15, 30));
    public static final int SHIFT_MINUTES = 120;
    /** Số suất mỗi bác sĩ mỗi ca (trung bình khoảng 24 phút một lượt). */
    public static final int SHIFT_CAPACITY = 5;
    private static final Instant FAR_PAST = Instant.EPOCH;
    private static final Instant FAR_FUTURE = Instant.parse("9999-12-31T00:00:00Z");
    private static final TypeReference<List<Map<String, Object>>> LIST_OF_MAPS = new TypeReference<>() {
    };

    private final AppointmentRepository appointments;
    private final EncounterRepository encounters;
    private final PatientFactService patientFacts;
    private final IdentityClient identity;
    private final ConsultationClient consultation;
    private final AttachmentStore store;
    private final AiClient ai;
    private final ObjectMapper json;
    private final AppointmentMapper mapper;

    // ---------------------------------------------------------------- bệnh nhân

    @Transactional
    public AppointmentOutput book(String userId, BookAppointmentInput input) {
        ownProfile(userId, input.patientProfileId());
        IdentityClient.UserRef doctor = identity.getUser(input.doctorId()).filter(u -> "doctor".equals(u.role()))
                .orElseThrow(() -> AppException.notFound("bác sĩ"));
        if (!input.scheduledAt().isAfter(Instant.now())) {
            throw AppException.invalid("Thời gian hẹn phải ở tương lai.");
        }
        if (!SHIFT_STARTS.contains(LocalTime.ofInstant(input.scheduledAt(), CLINIC_ZONE))) {
            throw AppException.invalid("Giờ hẹn phải là giờ bắt đầu của một ca khám.");
        }
        // Hai người cùng đặt suất cuối có thể vượt giới hạn 1 suất: đồ án chấp nhận, muốn chặt thì khoá theo (bác sĩ, ca) trong transaction.
        if (seatsTaken(doctor.id(), input.scheduledAt()) >= SHIFT_CAPACITY) {
            throw AppException.conflict("Ca này đã đủ " + SHIFT_CAPACITY + " suất, hãy chọn ca khác.");
        }
        Appointment appointment = new Appointment();
        appointment.patientProfileId = input.patientProfileId();
        appointment.doctorId = doctor.id();
        appointment.doctorName = doctor.fullName();
        appointment.scheduledAt = input.scheduledAt();
        appointment.reason = input.reason().trim();
        appointment.createdAt = Instant.now();
        appointments.save(appointment);
        extractIntakeFactsAfterCommit(appointment.id, appointment.reason);
        return output(appointment, null);
    }

    /** Các ca trong ngày `date` (giờ Việt Nam) kèm bác sĩ đã đủ suất; bệnh nhân chọn ca trước rồi chọn bác sĩ còn suất. */
    public List<SlotOutput> listSlots(LocalDate date) {
        Instant now = Instant.now();
        List<Appointment> held = appointments.findByStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(HOLDS_SEAT,
                date.atStartOfDay(CLINIC_ZONE).toInstant(), date.plusDays(1).atStartOfDay(CLINIC_ZONE).toInstant());
        return SHIFT_STARTS.stream().map(t -> {
            Instant start = date.atTime(t).atZone(CLINIC_ZONE).toInstant();
            Instant end = start.plus(SHIFT_MINUTES, ChronoUnit.MINUTES);
            // đếm theo khoảng của ca để lịch cũ đặt lệch giờ (ca 30 phút trước đây) vẫn tính vào ca chứa nó
            Map<String, Long> seatsByDoctor = held.stream().filter(a -> a.doctorId != null && !a.scheduledAt.isBefore(start) && a.scheduledAt.isBefore(end))
                    .collect(Collectors.groupingBy(a -> a.doctorId, Collectors.counting()));
            List<String> full = seatsByDoctor.entrySet().stream().filter(e -> e.getValue() >= SHIFT_CAPACITY).map(Map.Entry::getKey).sorted().toList();
            return new SlotOutput(start.toString(), end.toString(), t + " – " + t.plusMinutes(SHIFT_MINUTES), !start.isAfter(now), full);
        }).toList();
    }

    /** Đếm theo khoảng của ca, cùng cách với listSlots. */
    private long seatsTaken(String doctorId, Instant shiftStart) {
        return appointments.countByDoctorIdAndStatusInAndScheduledAtGreaterThanEqualAndScheduledAtLessThan(doctorId, HOLDS_SEAT, shiftStart,
                shiftStart.plus(SHIFT_MINUTES, ChronoUnit.MINUTES));
    }

    public List<AppointmentOutput> listMine(String userId) {
        List<String> profileIds = identity.listProfilesOfUser(userId).stream().map(IdentityClient.ProfileDetail::id).toList();
        if (profileIds.isEmpty()) {
            return List.of();
        }
        List<Appointment> mine = appointments.findByPatientProfileIdInOrderByScheduledAtDesc(profileIds);
        Map<String, Encounter> encounterByAppointment = encountersOf(mine);
        return mine.stream().map(a -> output(a, encounterByAppointment.get(a.id))).toList();
    }

    @Transactional
    public AppointmentOutput cancelMine(String userId, String appointmentId, String reason) {
        Appointment appointment = get(appointmentId);
        ownProfile(userId, appointment.patientProfileId);
        return cancel(appointment, reason);
    }

    // ---------------------------------------------------------------- bác sĩ

    public List<DoctorAppointmentItemOutput> listForDoctor(String doctorId, Instant start, Instant end, String status) {
        List<Appointment> found = appointments.findForDoctor(doctorId, start == null ? FAR_PAST : start, end == null ? FAR_FUTURE : end, status);
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        Map<String, List<PatientFact>> longTerm = longTermOf(profiles.keySet());
        Map<String, Encounter> encounterByAppointment = encountersOf(found);
        return found.stream().map(a -> item(a, encounterByAppointment.get(a.id), profiles.get(a.patientProfileId),
                longTerm.getOrDefault(a.patientProfileId, List.of()))).toList();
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

    /** Một transaction: lịch thành in_progress và tạo lần khám. */
    @Transactional
    public DoctorAppointmentDetailOutput startEncounter(String doctorId, String appointmentId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        if (!"checked_in".equals(appointment.status) || !doctorId.equals(appointment.doctorId)) {
            throw AppException.conflict("Chỉ bắt đầu khám được lịch của bạn mà lễ tân đã check-in.");
        }
        appointment.status = "in_progress";
        appointments.save(appointment);
        // Tiếp nhận lại dùng lần khám cũ để giữ đúng một lần khám trên mỗi lịch.
        if (encounters.findByAppointmentId(appointment.id).isPresent()) {
            return detailOf(appointment);
        }
        Encounter encounter = new Encounter();
        encounter.appointmentId = appointment.id;
        encounter.patientProfileId = appointment.patientProfileId;
        encounter.doctorId = doctorId;
        encounter.openedAt = Instant.now();
        encounters.save(encounter);
        return detailOf(appointment);
    }

    /** Bác sĩ bấm nhầm / cần khám người khác trước: đưa ca đang khám về "đã check-in", giữ giờ check-in nên STT không đổi. */
    @Transactional
    public DoctorAppointmentDetailOutput revertStart(String doctorId, String appointmentId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        Encounter encounter = encounters.findByAppointmentId(appointment.id).orElse(null);
        if (!"in_progress".equals(appointment.status) || encounter == null || !"open".equals(encounter.status)) {
            throw AppException.conflict("Chỉ huỷ tiếp nhận được ca đang khám, chưa chốt kết luận.");
        }
        appointment.status = "checked_in";
        appointments.save(appointment);
        return detailOf(appointment);
    }

    // ---------------------------------------------------------------- lễ tân

    /** Mọi lịch trong khoảng [start, end) kèm thông tin hồ sơ; màn check-in tự lọc bỏ lịch chờ xác nhận / đã huỷ. */
    public List<DoctorAppointmentItemOutput> listForReception(Instant start, Instant end) {
        List<Appointment> found = appointments.findForReception(start, end);
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        Map<String, Encounter> encounterByAppointment = encountersOf(found);
        // lễ tân không xem giả thuyết AI, dữ kiện dài hạn hay mô tả bệnh: chỉ thông tin hành chính
        return found.stream().map(a -> mapper.toItem(output(a, encounterByAppointment.get(a.id)),
                patientDto(a.patientProfileId, profiles.get(a.patientProfileId), List.of()))).map(this::withoutReason).toList();
    }

    @Transactional
    public DoctorAppointmentItemOutput checkIn(String appointmentId) {
        Appointment appointment = get(appointmentId);
        if (!"confirmed".equals(appointment.status)) {
            throw AppException.conflict("Chỉ check-in được lịch đã hẹn (chưa check-in, chưa huỷ).");
        }
        if (!Instant.now().isBefore(shiftEnd(appointment))) {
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
        List<Appointment> missed = appointments.findByStatusAndScheduledAtLessThan("confirmed", now).stream().filter(a -> !now.isBefore(shiftEnd(a))).toList();
        missed.forEach(a -> a.status = "no_show");
        appointments.saveAll(missed);
        if (!missed.isEmpty()) {
            log.info("Tự chuyển {} lịch quá ca chưa check-in sang no_show", missed.size());
        }
    }

    /** Giờ kết thúc của ca chứa giờ hẹn; lịch cũ lệch ca thì lấy ca bắt đầu gần nhất trước giờ hẹn. */
    private static Instant shiftEnd(Appointment appointment) {
        java.time.ZonedDateTime at = appointment.scheduledAt.atZone(CLINIC_ZONE);
        LocalTime start = SHIFT_STARTS.stream().filter(s -> !s.isAfter(at.toLocalTime())).reduce((a, b) -> b).orElse(at.toLocalTime());
        return at.toLocalDate().atTime(start).atZone(CLINIC_ZONE).plusMinutes(SHIFT_MINUTES).toInstant();
    }

    // ---------------------------------------------------------------- dùng chung với báo cáo kết luận

    public FileDto fileDto(String storageKey) {
        String name = storageKey.substring(storageKey.lastIndexOf('/') + 1);
        String ext = name.contains(".") ? name.substring(name.lastIndexOf('.') + 1).toLowerCase() : "";
        String type = switch (ext) {
            case "png" -> "image/png";
            case "webp" -> "image/webp";
            case "jpg", "jpeg" -> "image/jpeg";
            default -> "application/octet-stream";
        };
        return new FileDto(name, storageKey, type, null, null, store.presignedUrl(storageKey));
    }

    /** Fact kèm tin nguồn: nội dung tin lấy từ consultation theo `sourceMessageId` ghi trên cạnh graph; không lấy được tin thì không có nguồn. */
    public List<ClinicalFactOutput> factOutputs(List<PatientFact> list) {
        if (list.isEmpty()) {
            return List.of();
        }
        Map<String, ConsultationClient.MessageInfo> messages = consultation.getMessages(list.stream().map(f -> f.sourceMessageId).filter(Objects::nonNull)
                .collect(Collectors.toCollection(LinkedHashSet::new)));
        return list.stream().map(f -> {
            ConsultationClient.MessageInfo m = f.sourceMessageId == null ? null : messages.get(f.sourceMessageId);
            return m == null ? mapper.toFact(f, List.of(), List.of()) : mapper.toFact(f, List.of(m.id()), List.of(mapper.toSourceMessage(m)));
        }).toList();
    }

    public PatientProfileDto patientDto(String profileId, IdentityClient.ProfileDetail profile, List<PatientFact> longTerm) {
        String allergies = longTermText(longTerm, "allergy"), history = longTermText(longTerm, "history");
        if (profile == null) {
            return new PatientProfileDto(profileId, "Bệnh nhân", "", "male", "self", null, allergies, history);
        }
        return mapper.toPatient(profile, allergies, history);
    }

    public Map<String, List<PatientFact>> longTermOf(Collection<String> profileIds) {
        return patientFacts.longTermOf(profileIds);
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
        return output(appointment, encounters.findByAppointmentId(appointment.id).orElse(null));
    }

    private AppointmentOutput output(Appointment appointment, Encounter encounter) {
        return mapper.toOutput(appointment, encounter);
    }

    private DoctorAppointmentItemOutput item(Appointment a, Encounter encounter, IdentityClient.ProfileDetail profile, List<PatientFact> longTerm) {
        return mapper.toItem(output(a, encounter), patientDto(a.patientProfileId, profile, longTerm));
    }

    private DoctorAppointmentDetailOutput detailOf(Appointment a) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        List<PatientFact> longTerm = longTermOf(List.of(a.patientProfileId)).getOrDefault(a.patientProfileId, List.of());
        DoctorAppointmentItemOutput item = item(a, encounters.findByAppointmentId(a.id).orElse(null), profile, longTerm);
        return mapper.toDetail(item, intakeFacts(a), factOutputs(patientFacts.lesionFacts(a.patientProfileId)), factOutputs(longTerm));
    }

    private DoctorAppointmentItemOutput receptionItem(Appointment a) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        return withoutReason(mapper.toItem(output(a, encounters.findByAppointmentId(a.id).orElse(null)),
                patientDto(a.patientProfileId, profile, List.of())));
    }

    /** Mô tả bệnh là thông tin y tế, lễ tân không cần đọc. */
    private DoctorAppointmentItemOutput withoutReason(DoctorAppointmentItemOutput i) {
        return new DoctorAppointmentItemOutput(i.id(), i.patientProfileId(), i.doctorId(), i.doctorName(),
                i.scheduledAt(), i.status(), "", i.cancelReason(), i.createdAt(), i.encounterId(), i.patient(), i.checkedInAt());
    }

    private static String longTermText(List<PatientFact> facts, String type) {
        return facts.stream().filter(f -> type.equals(f.factType))
                .map(f -> f.detail.isEmpty() ? f.label : f.label + " (" + f.detail + ")").collect(Collectors.joining("; "));
    }

    private List<IntakeFactOutput> intakeFacts(Appointment a) {
        return readMaps(a.intakeFacts).stream().map(f -> new IntakeFactOutput(text(f, "fact_type"), text(f, "template_label"), text(f, "detail"),
                text(f, "site_text"), text(f, "onset_text"))).toList();
    }

    private static String text(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value == null ? "" : value.toString();
    }

    /** Gọi AI sau khi lịch đã lưu, ở luồng riêng: đặt lịch không chờ LLM; lỗi chỉ ghi log và để danh sách rỗng. */
    private void extractIntakeFactsAfterCommit(String appointmentId, String description) {
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                CompletableFuture.runAsync(() -> {
                    try {
                        List<Map<String, String>> facts = ai.extractFactsFromDescription(description, List.of(), "patient").stream()
                                .map(f -> Map.of("fact_type", f.factType(), "template_label", f.label(), "detail", nullToEmpty(f.detail()),
                                        "site_text", nullToEmpty(f.siteText()), "onset_text", nullToEmpty(f.onsetText()))).toList();
                        appointments.findById(appointmentId).ifPresent(a -> {
                            a.intakeFacts = json.writeValueAsString(facts);
                            appointments.save(a);
                        });
                    } catch (RuntimeException e) {
                        log.warn("Không trích được dữ kiện từ mô tả đặt lịch {}: {}", appointmentId, e.getMessage());
                    }
                });
            }
        });
    }

    private static String nullToEmpty(String value) {
        return value == null ? "" : value;
    }

    private Map<String, Encounter> encountersOf(Collection<Appointment> list) {
        return list.isEmpty() ? Map.of() : encounters.findByAppointmentIdIn(list.stream().map(a -> a.id).toList()).stream()
                .collect(Collectors.toMap(e -> e.appointmentId, Function.identity()));
    }

    private List<Map<String, Object>> readMaps(String text) {
        return text == null || text.isBlank() ? List.of() : json.readValue(text, LIST_OF_MAPS);
    }

}
