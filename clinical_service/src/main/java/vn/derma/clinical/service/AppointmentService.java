package vn.derma.clinical.service;

import lombok.AllArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.util.concurrent.CompletableFuture;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashMap;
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
import vn.derma.clinical.common.ClinicalCodes;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.BookAppointmentInput;
import vn.derma.clinical.dto.AppointmentDtos.ClinicalFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorEpisodeOutput;
import vn.derma.clinical.dto.AppointmentDtos.FileDto;
import vn.derma.clinical.dto.AppointmentDtos.HypothesisEvidenceOutput;
import vn.derma.clinical.dto.AppointmentDtos.HypothesisOutput;
import vn.derma.clinical.dto.AppointmentDtos.ImagePredictionOutput;
import vn.derma.clinical.dto.AppointmentDtos.IntakeFactOutput;
import vn.derma.clinical.dto.AppointmentDtos.LabelScoreOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientEpisodeOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;
import vn.derma.clinical.dto.AppointmentDtos.SlotOutput;
import vn.derma.clinical.dto.AppointmentDtos.SourceMessageOutput;
import vn.derma.clinical.entity.AiHypothesis;
import vn.derma.clinical.entity.Appointment;
import vn.derma.clinical.entity.ClinicalEpisode;
import vn.derma.clinical.model.PatientFact;
import vn.derma.clinical.entity.Encounter;
import vn.derma.clinical.mapper.AppointmentMapper;
import vn.derma.clinical.repository.AiHypothesisRepository;
import vn.derma.clinical.repository.AppointmentRepository;
import vn.derma.clinical.repository.ClinicalEpisodeRepository;
import vn.derma.clinical.repository.EncounterRepository;

/** Đặt lịch khám (chọn bác sĩ + mô tả), bác sĩ xác nhận, lễ tân check-in, bác sĩ bắt đầu khám. */
@Slf4j
@Service
@AllArgsConstructor
public class AppointmentService {

    private static final Set<String> ACTIVE = Set.of("requested", "confirmed", "checked_in", "in_progress");
    /** Lịch còn giữ suất trong ca: huỷ / không đến thì trả suất. */
    private static final Set<String> HOLDS_SEAT = Set.of("requested", "confirmed", "checked_in", "in_progress", "done");
    public static final ZoneId CLINIC_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    /** Ca khám 2 giờ theo giờ Việt Nam (giờ bắt đầu); đặt lịch giữ một suất trong ca, thứ tự khám theo giờ check-in. */
    public static final List<LocalTime> SHIFT_STARTS = List.of(LocalTime.of(8, 0), LocalTime.of(10, 0), LocalTime.of(13, 30), LocalTime.of(15, 30));
    public static final int SHIFT_MINUTES = 120;
    /** Số suất mỗi bác sĩ mỗi ca (trung bình khoảng 24 phút một lượt). */
    public static final int SHIFT_CAPACITY = 5;
    /** Vùng của đợt tạo lúc bắt đầu khám cho lịch không gắn đợt từ chat. */
    private static final String UNKNOWN_SITE = "nhieu_vung";
    private static final Instant FAR_PAST = Instant.EPOCH;
    private static final Instant FAR_FUTURE = Instant.parse("9999-12-31T00:00:00Z");
    private static final TypeReference<List<Map<String, Object>>> LIST_OF_MAPS = new TypeReference<>() {
    };
    private static final TypeReference<List<String>> LIST_OF_STRINGS = new TypeReference<>() {
    };

    private final AppointmentRepository appointments;
    private final EncounterRepository encounters;
    private final ClinicalEpisodeRepository episodes;
    private final AiHypothesisRepository hypotheses;
    private final PatientFactService patientFacts;
    private final ClinicalRecordService records;
    private final IdentityClient identity;
    private final ConsultationClient consultation;
    private final AttachmentStore store;
    private final AiClient ai;
    private final ObjectMapper json;
    private final AppointmentMapper mapper;

    // ---------------------------------------------------------------- bệnh nhân

    public List<PatientEpisodeOutput> listEpisodes(String userId, String profileId) {
        ownProfile(userId, profileId);
        return patientEpisodes(episodes.findActiveOfProfile(profileId));
    }

    @Transactional
    public AppointmentOutput book(String userId, BookAppointmentInput input) {
        ownProfile(userId, input.patientProfileId());
        IdentityClient.UserRef doctor = identity.getUser(input.doctorId()).filter(u -> "doctor".equals(u.role()))
                .orElseThrow(() -> AppException.notFound("bác sĩ"));
        ClinicalEpisode episode = null;
        if (input.episodeId() != null && !input.episodeId().isBlank()) {
            episode = episodes.findById(input.episodeId()).filter(e -> e.patientProfileId.equals(input.patientProfileId()))
                    .orElseThrow(() -> AppException.notFound("đợt bệnh của hồ sơ này"));
            String reason = notBookableReason(episode);
            if (reason != null) {
                throw AppException.invalid(reason);
            }
        }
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
        appointment.episodeId = episode == null ? null : episode.id;
        appointment.doctorId = doctor.id();
        appointment.doctorName = doctor.fullName();
        appointment.scheduledAt = input.scheduledAt();
        appointment.reason = input.reason().trim();
        appointment.createdAt = Instant.now();
        appointments.save(appointment);
        if (episode != null) {
            refreshSummary(episode, true);
        }
        extractIntakeFactsAfterCommit(appointment.id, appointment.reason);
        return output(appointment, episode, null);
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
        Map<String, ClinicalEpisode> byId = episodesById(mine.stream().map(a -> a.episodeId).toList());
        Map<String, Encounter> encounterByAppointment = encountersOf(mine);
        return mine.stream().map(a -> output(a, byId.get(a.episodeId), encounterByAppointment.get(a.id))).toList();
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
        Map<String, ClinicalEpisode> episodeById = episodesById(found.stream().map(a -> a.episodeId).toList());
        Map<String, List<AiHypothesis>> hypothesesByEpisode = hypothesesOf(episodeById.keySet());
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        Map<String, List<PatientFact>> longTerm = longTermOf(profiles.keySet());
        Map<String, Encounter> encounterByAppointment = encountersOf(found);
        return found.stream().map(a -> item(a, episodeById.get(a.episodeId), encounterByAppointment.get(a.id), profiles.get(a.patientProfileId),
                longTerm.getOrDefault(a.patientProfileId, List.of()), hypothesesByEpisode.getOrDefault(a.episodeId, List.of()))).toList();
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

    @Transactional
    public DoctorAppointmentDetailOutput changeEpisode(String doctorId, String appointmentId, String episodeId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        if (!Set.of("requested", "confirmed", "checked_in").contains(appointment.status)) {
            throw AppException.conflict("Chỉ đổi được đợt bệnh trước khi bắt đầu khám.");
        }
        ClinicalEpisode episode = episodes.findById(episodeId).filter(e -> e.patientProfileId.equals(appointment.patientProfileId))
                .orElseThrow(() -> AppException.notFound("đợt bệnh của bệnh nhân này"));
        if (!episode.id.equals(appointment.episodeId)) {
            String reason = notBookableReason(episode);
            if (reason != null) {
                throw AppException.invalid(reason);
            }
            appointment.episodeId = episode.id;
            appointments.save(appointment);
            refreshSummary(episode, true);
        }
        return detailOf(appointment);
    }

    /** Một transaction: lịch thành in_progress, đợt thành in_exam (khoá giả thuyết), tạo lần khám. */
    @Transactional
    public DoctorAppointmentDetailOutput startEncounter(String doctorId, String appointmentId) {
        Appointment appointment = doctorAppointment(doctorId, appointmentId);
        if (!"checked_in".equals(appointment.status) || !doctorId.equals(appointment.doctorId)) {
            throw AppException.conflict("Chỉ bắt đầu khám được lịch của bạn mà lễ tân đã check-in.");
        }
        ClinicalEpisode episode = appointment.episodeId == null ? episodeForExam(appointment) : episode(appointment.episodeId);
        if (!"open".equals(episode.status)) {
            throw AppException.conflict("Đợt bệnh không còn mở, hãy đổi sang đợt khác hoặc huỷ lịch.");
        }
        refreshSummary(episode, true);
        episode.status = "in_exam";
        episodes.save(episode);
        appointment.status = "in_progress";
        appointments.save(appointment);
        // tiếp nhận lại sau khi đã huỷ tiếp nhận: dùng lại lần khám (và kênh trao đổi) cũ, không mở lần mới
        if (encounters.findByAppointmentId(appointment.id).isPresent()) {
            return detailOf(appointment);
        }
        Encounter encounter = new Encounter();
        encounter.appointmentId = appointment.id;
        encounter.patientProfileId = appointment.patientProfileId;
        encounter.doctorId = doctorId;
        encounter.openedAt = Instant.now();
        encounters.save(encounter);
        // gọi mạng sau khi commit để không giữ kết nối DB; lỗi thì kênh được tạo bù lúc chốt kết luận
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                consultation.openFollowupChannel(encounter.id, appointment.patientProfileId, doctorId);
            }
        });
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
        // mở khoá giả thuyết: đợt quay lại "open" như trước khi tiếp nhận
        ClinicalEpisode episode = episode(appointment.episodeId);
        if ("in_exam".equals(episode.status)) {
            episode.status = "open";
            episodes.save(episode);
        }
        return detailOf(appointment);
    }

    // ---------------------------------------------------------------- lễ tân

    /** Mọi lịch trong khoảng [start, end) kèm thông tin hồ sơ; màn check-in tự lọc bỏ lịch chờ xác nhận / đã huỷ. */
    public List<DoctorAppointmentItemOutput> listForReception(Instant start, Instant end) {
        List<Appointment> found = appointments.findForReception(start, end);
        Map<String, ClinicalEpisode> episodeById = episodesById(found.stream().map(a -> a.episodeId).toList());
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(found.stream().map(a -> a.patientProfileId).collect(Collectors.toSet()));
        Map<String, Encounter> encounterByAppointment = encountersOf(found);
        // lễ tân không xem giả thuyết AI, dữ kiện dài hạn hay mô tả bệnh: chỉ thông tin hành chính
        return found.stream().map(a -> mapper.toItem(output(a, episodeById.get(a.episodeId), encounterByAppointment.get(a.id)),
                patientDto(a.patientProfileId, profiles.get(a.patientProfileId), List.of()), null)).map(this::withoutReason).toList();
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

    public ClinicalEpisode episode(String episodeId) {
        return episodes.findById(episodeId).orElseThrow(() -> AppException.notFound("đợt bệnh"));
    }

    public List<HypothesisOutput> hypothesisOutputs(String episodeId) {
        return hypotheses.findByEpisodeIdOrderByRankAsc(episodeId).stream().map(this::hypothesisOutput).toList();
    }

    public DoctorEpisodeOutput doctorEpisode(ClinicalEpisode episode, List<PatientFact> episodeFacts) {
        return mapper.toDoctorEpisode(episode, readStrings(episode.redFlags), hypothesisOutputs(episode.id), factOutputs(episodeFacts), imagePredictions(episode));
    }

    public List<ImagePredictionOutput> imagePredictions(ClinicalEpisode episode) {
        List<ImagePredictionOutput> out = new ArrayList<>();
        for (Map<String, Object> p : readMaps(episode.imagePredictions)) {
            String key = String.valueOf(p.get("storage_key"));
            List<LabelScoreOutput> topK = new ArrayList<>();
            if (p.get("top_k") instanceof List<?> items) {
                for (Object item : items) {
                    if (item instanceof Map<?, ?> t) {
                        String label = String.valueOf(t.get("label"));
                        topK.add(new LabelScoreOutput(label, codeLabel(label), t.get("score") instanceof Number n ? n.doubleValue() : 0));
                    }
                }
            }
            out.add(new ImagePredictionOutput(key, fileDto(key), topK));
        }
        return out;
    }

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
        String allergies = ClinicalRecordService.longTermText(longTerm, "allergy"), history = ClinicalRecordService.longTermText(longTerm, "history");
        if (profile == null) {
            return new PatientProfileDto(profileId, "Bệnh nhân", "", "male", "self", null, allergies, history);
        }
        return mapper.toPatient(profile, allergies, history);
    }

    public Map<String, List<PatientFact>> longTermOf(Collection<String> profileIds) {
        return patientFacts.longTermOf(profileIds);
    }

    public String siteLabel(String site) {
        return ClinicalCodes.BODY_SITE_LABELS.getOrDefault(site, site);
    }

    public String codeLabel(String code) {
        return ClinicalCodes.DIAGNOSIS_CODE_LABELS.getOrDefault(code, code);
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
        // đợt vẫn open: bệnh nhân chat tiếp rồi đặt lại lịch khác
        return output(appointment, episodeOrNull(appointment.episodeId), encounters.findByAppointmentId(appointment.id).orElse(null));
    }

    String notBookableReason(ClinicalEpisode episode) {
        if (!"open".equals(episode.status)) {
            return "Đợt bệnh này không còn mở.";
        }
        if (records.isExpired(episode, Instant.now())) {
            return "Đợt bệnh đã quá hạn không cập nhật, hãy mô tả lại triệu chứng trong chat.";
        }
        if (appointments.existsByEpisodeIdAndStatusIn(episode.id, ACTIVE)) {
            return "Đợt bệnh này đã có lịch hẹn.";
        }
        return null;
    }

    private void refreshSummary(ClinicalEpisode episode, boolean force) {
        if (!force && episode.summaryAt != null && !episode.summaryAt.isBefore(episode.updatedAt)) {
            return;
        }
        List<PatientFact> lesionFacts = patientFacts.lesionFacts(episode.patientProfileId);
        List<PatientFact> longTerm = longTermOf(List.of(episode.patientProfileId)).getOrDefault(episode.patientProfileId, List.of());
        episode.summary = ClinicalRecordService.buildEpisodeSummary(episode, lesionFacts, longTerm, hypotheses.findByEpisodeIdOrderByRankAsc(episode.id), readStrings(episode.redFlags));
        episode.summaryAt = Instant.now();
        episodes.save(episode);
    }

    private List<PatientEpisodeOutput> patientEpisodes(List<ClinicalEpisode> list) {
        List<String> ids = list.stream().map(e -> e.id).toList();
        // graph không tách fact theo đợt-vùng: mọi đợt của một hồ sơ hiển thị cùng bộ dữ kiện theo tổn thương của hồ sơ đó
        Map<String, List<PatientFact>> lesionFactsByProfile = new HashMap<>();
        list.stream().map(e -> e.patientProfileId).distinct().forEach(id -> lesionFactsByProfile.put(id, patientFacts.lesionFacts(id)));
        Map<String, Appointment> active = new HashMap<>();
        if (!ids.isEmpty()) {
            appointments.findByEpisodeIdInAndStatusIn(ids, ACTIVE).forEach(a -> active.put(a.episodeId, a));
        }
        Map<String, Encounter> encounterByAppointment = encountersOf(new ArrayList<>(active.values()));
        return list.stream().map(e -> {
            String reason = notBookableReason(e);
            Appointment appointment = active.get(e.id);
            return mapper.toPatientEpisode(e, lesionFactsByProfile.getOrDefault(e.patientProfileId, List.of()).stream().map(f -> (f.present ? "" : "Không có ") + (f.detail.isEmpty() ? f.label : f.label + ": " + f.detail)).toList(),
                    reason == null, reason, appointment == null ? null : output(appointment, e, encounterByAppointment.get(appointment.id)));
        }).toList();
    }

    private AppointmentOutput output(Appointment a, ClinicalEpisode episode, Encounter encounter) {
        return mapper.toOutput(a, episode, encounter);
    }

    private DoctorAppointmentItemOutput item(Appointment a, ClinicalEpisode episode, Encounter encounter, IdentityClient.ProfileDetail profile,
            List<PatientFact> longTerm, List<AiHypothesis> hypothesisList) {
        return mapper.toItem(output(a, episode, encounter), patientDto(a.patientProfileId, profile, longTerm), hypothesisList.isEmpty() ? null : hypothesisList.get(0).disease);
    }

    private DoctorAppointmentDetailOutput detailOf(Appointment a) {
        ClinicalEpisode episode = episodeOrNull(a.episodeId);
        if (episode != null) {
            refreshSummary(episode, false);
        }
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        List<PatientFact> longTerm = longTermOf(List.of(a.patientProfileId)).getOrDefault(a.patientProfileId, List.of());
        List<AiHypothesis> hypothesisList = episode == null ? List.of() : hypotheses.findByEpisodeIdOrderByRankAsc(episode.id);
        DoctorAppointmentItemOutput item = item(a, episode, encounters.findByAppointmentId(a.id).orElse(null), profile, longTerm, hypothesisList);
        List<ClinicalEpisode> others = episodes.findActiveOfProfile(a.patientProfileId).stream().filter(e -> episode == null || !e.id.equals(episode.id)).toList();
        // lịch chưa gắn đợt: chưa có giả thuyết, dữ kiện theo tổn thương của hồ sơ vẫn hiện ở các đợt khác (nếu có)
        return mapper.toDetail(item, episode == null ? null : doctorEpisode(episode, patientFacts.lesionFacts(a.patientProfileId)), intakeFacts(a),
                factOutputs(longTerm), patientEpisodes(others));
    }

    private ClinicalEpisode episodeOrNull(String episodeId) {
        return episodeId == null ? null : episode(episodeId);
    }

    /** Lịch không gắn đợt từ chat: dùng đợt "nhiều vùng" đang mở của hồ sơ, chưa có thì tạo (mỗi vùng tối đa 1 đợt hoạt động). */
    private ClinicalEpisode episodeForExam(Appointment appointment) {
        ClinicalEpisode episode = episodes.findActive(appointment.patientProfileId, UNKNOWN_SITE).orElseGet(() -> {
            ClinicalEpisode created = new ClinicalEpisode();
            created.patientProfileId = appointment.patientProfileId;
            created.bodySite = UNKNOWN_SITE;
            created.openedAt = Instant.now();
            created.updatedAt = created.openedAt;
            return episodes.save(created);
        });
        if (appointments.existsByEpisodeIdAndStatusIn(episode.id, ACTIVE)) {
            throw AppException.conflict("Hồ sơ đang có một lịch khác gắn đợt bệnh chung, hãy gắn lịch này vào một đợt bệnh trước khi khám.");
        }
        appointment.episodeId = episode.id;
        return episode;
    }

    private DoctorAppointmentItemOutput receptionItem(Appointment a) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(a.patientProfileId)).get(a.patientProfileId);
        DoctorAppointmentItemOutput item = mapper.toItem(output(a, episodeOrNull(a.episodeId), encounters.findByAppointmentId(a.id).orElse(null)),
                patientDto(a.patientProfileId, profile, List.of()), null);
        return withoutReason(item);
    }

    /** Mô tả bệnh là thông tin y tế, lễ tân không cần đọc. */
    private DoctorAppointmentItemOutput withoutReason(DoctorAppointmentItemOutput i) {
        return new DoctorAppointmentItemOutput(i.id(), i.patientProfileId(), i.episodeId(), i.bodySite(), i.bodySiteLabel(), i.doctorId(), i.doctorName(),
                i.scheduledAt(), i.status(), "", i.cancelReason(), i.createdAt(), i.encounterId(), i.patient(), null, i.checkedInAt());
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

    private HypothesisOutput hypothesisOutput(AiHypothesis h) {
        List<HypothesisEvidenceOutput> evidence = new ArrayList<>();
        for (Map<String, Object> e : readMaps(h.evidence)) {
            @SuppressWarnings("unchecked")
            Map<String, Object> ref = e.get("ref") instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
            evidence.add(new HypothesisEvidenceOutput(String.valueOf(e.getOrDefault("source", "")), String.valueOf(e.getOrDefault("text", "")), ref));
        }
        return mapper.toHypothesis(h, evidence, readStrings(h.missing));
    }

    private Map<String, ClinicalEpisode> episodesById(Collection<String> ids) {
        // HashMap: người gọi tra bằng episodeId có thể null (lịch chưa gắn đợt), Map.of().get(null) ném NPE
        Map<String, ClinicalEpisode> out = new HashMap<>();
        List<String> known = ids.stream().filter(Objects::nonNull).distinct().toList();
        if (!known.isEmpty()) {
            episodes.findAllByIdIn(known).forEach(e -> out.put(e.id, e));
        }
        return out;
    }

    private Map<String, List<AiHypothesis>> hypothesesOf(Collection<String> episodeIds) {
        Map<String, List<AiHypothesis>> out = new HashMap<>();
        if (!episodeIds.isEmpty()) {
            hypotheses.findByEpisodeIdInOrderByRankAsc(episodeIds).forEach(h -> out.computeIfAbsent(h.episodeId, k -> new ArrayList<>()).add(h));
        }
        return out;
    }

    private Map<String, Encounter> encountersOf(Collection<Appointment> list) {
        return list.isEmpty() ? Map.of() : encounters.findByAppointmentIdIn(list.stream().map(a -> a.id).toList()).stream()
                .collect(Collectors.toMap(e -> e.appointmentId, Function.identity()));
    }

    private List<Map<String, Object>> readMaps(String text) {
        return text == null || text.isBlank() ? List.of() : json.readValue(text, LIST_OF_MAPS);
    }

    private List<String> readStrings(String text) {
        return text == null || text.isBlank() ? List.of() : json.readValue(text, LIST_OF_STRINGS);
    }
}
