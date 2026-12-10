package vn.derma.encounter.service;

import lombok.AllArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import vn.derma.encounter.client.ClinicalClient;
import vn.derma.encounter.client.IdentityClient;
import vn.derma.encounter.common.AppException;
import vn.derma.encounter.common.ClinicalCodes;
import vn.derma.encounter.dto.EncounterDtos.Assessment;
import vn.derma.encounter.dto.EncounterDtos.DiagnosisOptionOutput;
import vn.derma.encounter.dto.EncounterDtos.EncounterDraftOutput;
import vn.derma.encounter.dto.EncounterDtos.EncounterRefOutput;
import vn.derma.encounter.dto.EncounterDtos.ClinicalNotesOutput;
import vn.derma.encounter.dto.EncounterDtos.FactInput;
import vn.derma.encounter.dto.EncounterDtos.FileDto;
import vn.derma.encounter.dto.EncounterDtos.FinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.FinalReportItemOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientFinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientImageOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientProfileDto;
import vn.derma.encounter.dto.EncounterDtos.FinalizeInput;
import vn.derma.encounter.dto.EncounterDtos.LesionInput;
import vn.derma.encounter.dto.EncounterDtos.OpenEncounterInput;
import vn.derma.encounter.dto.EncounterDtos.ReportSectionsInput;
import vn.derma.encounter.dto.EncounterDtos.Snapshot;
import vn.derma.encounter.dto.EncounterDtos.SnapshotProfile;
import vn.derma.encounter.dto.EncounterDtos.TestInput;
import vn.derma.encounter.dto.EncounterDtos.TestParameterInput;
import vn.derma.encounter.entity.Encounter;
import vn.derma.encounter.entity.ExamLesion;
import vn.derma.encounter.entity.FinalReport;
import vn.derma.encounter.entity.PatientImage;
import vn.derma.encounter.entity.TestParameter;
import vn.derma.encounter.entity.TestResult;
import vn.derma.encounter.mapper.EncounterMapper;
import vn.derma.encounter.repository.EncounterRepository;

/** Nghiệp vụ của aggregate lần khám: mở (từ lịch hẹn đã check-in), lưu nháp form khám, chốt và đọc phiếu kết luận. */
@Service
@Slf4j
@AllArgsConstructor
public class EncounterService {

    private static final int DRAFT_MAX_CHARS = 200_000;
    private static final Set<String> FLAGS = Set.of("low", "high", "abnormal");
    private static final Set<String> IMAGE_TYPES = Set.of("image/jpeg", "image/png", "image/webp");
    private static final int IMAGE_MAX_BYTES = 10 * 1024 * 1024;
    private static final TypeReference<Map<String, Object>> MAP = new TypeReference<>() {
    };

    private final EncounterRepository encounters;
    private final IdentityClient identity;
    private final ClinicalClient clinical;
    private final AttachmentStore store;
    private final TransactionTemplate tx;
    private final ObjectMapper json;
    private final EncounterMapper mapper;

    // ---------------------------------------------------------------- mở

    /** Clinical gọi khi bác sĩ bắt đầu khám; gọi lại cho cùng lịch trả lần khám cũ (tiếp nhận lại). */
    @Transactional
    public EncounterRefOutput open(OpenEncounterInput input) {
        Encounter encounter = encounters.findByAppointmentId(input.appointmentId()).orElseGet(() -> {
            Encounter created = new Encounter();
            created.appointmentId = input.appointmentId();
            created.patientProfileId = input.patientProfileId();
            created.doctorId = input.doctorId();
            created.openedAt = Instant.now();
            return encounters.save(created);
        });
        return new EncounterRefOutput(encounter.id, encounter.status);
    }

    public boolean hasData(String profileId) {
        return encounters.existsByPatientProfileId(profileId);
    }

    // ---------------------------------------------------------------- ghi nhận thăm khám (nháp)

    @Transactional(readOnly = true)
    public ClinicalNotesOutput clinicalNotes(String encounterId, String doctorId) {
        Encounter encounter = owned(encounterId, doctorId);
        if (encounter.clinicalNotes == null && encounter.lesions.isEmpty() && encounter.tests.isEmpty()) {
            return new ClinicalNotesOutput(null, readMap(encounter.reportDraft), null, imagesOf(encounter));
        }
        return new ClinicalNotesOutput(clinicalNotesOf(encounter), readMap(encounter.reportDraft),
                encounter.draftUpdatedAt == null ? null : encounter.draftUpdatedAt.toString(), imagesOf(encounter));
    }

    /** Tổn thương và xét nghiệm tách thành dòng của aggregate; phần còn lại giữ JSON. */
    @Transactional
    public ClinicalNotesOutput saveClinicalNotes(String encounterId, String doctorId, Map<String, Object> clinicalNotes, Map<String, Object> reportOutput) {
        Encounter encounter = owned(encounterId, doctorId);
        String output = reportOutput == null ? null : json.writeValueAsString(reportOutput);
        Map<String, Object> rest = new LinkedHashMap<>(clinicalNotes);
        Object lesionList = rest.remove("lesions");
        Object testList = rest.remove("tests");
        String restText = json.writeValueAsString(rest);
        if (json.writeValueAsString(clinicalNotes).length() + (output == null ? 0 : output.length()) > DRAFT_MAX_CHARS) {
            throw AppException.invalid("Nháp quá lớn, hãy rút gọn nội dung nhập.");
        }
        List<LesionInput> lesions = lesionList == null ? List.of() : json.convertValue(lesionList, new TypeReference<List<LesionInput>>() {
        });
        List<TestInput> tests = testList == null ? List.of() : json.convertValue(testList, new TypeReference<List<TestInput>>() {
        });
        encounter.saveDraft(restText, lesions.stream().map(EncounterService::toLesion).toList(), tests.stream().map(EncounterService::toTest).toList(), output);
        encounters.save(encounter);
        return new ClinicalNotesOutput(clinicalNotes, readMap(encounter.reportDraft), encounter.draftUpdatedAt.toString(), imagesOf(encounter));
    }

    // ---------------------------------------------------------------- ảnh khám

    /** Lưu file lên MinIO trước rồi mới ghi dòng; ghi DB lỗi thì file thành mồ côi (chưa có job dọn). */
    @Transactional
    public PatientImageOutput addImage(String encounterId, String doctorId, String fileName, String contentType, byte[] data) {
        Encounter encounter = owned(encounterId, doctorId);
        if (contentType == null || !IMAGE_TYPES.contains(contentType)) {
            throw AppException.badRequest("Định dạng không hỗ trợ: " + contentType + " (chỉ nhận JPEG, PNG, WebP).");
        }
        if (data.length > IMAGE_MAX_BYTES) {
            throw AppException.badRequest("Ảnh vượt quá 10MB.");
        }
        PatientImage image = new PatientImage();
        image.id = UUID.randomUUID().toString();
        image.fileName = fileName == null || fileName.isBlank() ? "anh-kham" : fileName;
        image.contentType = contentType;
        image.storageKey = "encounter/" + encounter.id + "/" + image.id + "." + contentType.substring(contentType.indexOf('/') + 1);
        encounter.addImage(image);
        store.put(image.storageKey, data, contentType);
        encounters.save(encounter);
        return imageOutput(image);
    }

    @Transactional
    public void removeImage(String encounterId, String doctorId, String imageId) {
        Encounter encounter = owned(encounterId, doctorId);
        PatientImage image = encounter.removeImage(imageId);
        encounters.save(encounter);
        try {
            store.remove(image.storageKey);
        } catch (Exception e) {
            log.warn("Đã xoá dòng ảnh {} nhưng không xoá được file {} trên MinIO: {}", imageId, image.storageKey, e.getMessage());
        }
    }

    private List<PatientImageOutput> imagesOf(Encounter encounter) {
        return encounter.images.stream().map(this::imageOutput).toList();
    }

    private PatientImageOutput imageOutput(PatientImage image) {
        FileDto file = new FileDto(image.fileName, image.storageKey, image.contentType, null, null, store.presignedUrl(image.storageKey));
        return mapper.toPatientImage(image, file);
    }

    // ---------------------------------------------------------------- form chốt

    public EncounterDraftOutput draftForEncounter(String encounterId, String doctorId) {
        Encounter encounter = owned(encounterId, doctorId);
        String profileId = encounter.patientProfileId;
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(profileId)).get(profileId);
        List<IdentityClient.ProfileFact> longTerm = profile == null ? List.of() : profile.longTermFacts();
        List<DiagnosisOptionOutput> options = ClinicalCodes.DIAGNOSIS_CODE_LABELS.entrySet().stream().sorted(Map.Entry.comparingByKey())
                .map(e -> new DiagnosisOptionOutput(e.getKey(), e.getValue())).toList();
        return new EncounterDraftOutput(patientDto(profileId, profile, longTerm), longTerm.stream().map(mapper::toDraftFact).toList(),
                encounterId, encounter.appointmentId, options);
    }

    // ---------------------------------------------------------------- chốt

    /**
     * Kiểm tra hết rồi mới báo clinical đóng lịch, sau đó lưu aggregate trong một transaction.
     * Clinical nhận lại nhiều lần không sao, nên lưu lỗi thì bác sĩ chốt lại được.
     */
    public FinalReportOutput finalizeEncounter(String encounterId, String doctorId, String doctorName, FinalizeInput body) {
        if (body.diagnosisCode() == null || !ClinicalCodes.DIAGNOSIS_CODE_LABELS.containsKey(body.diagnosisCode())) {
            throw AppException.invalid("Mã chẩn đoán không hợp lệ.");
        }
        validateInput(body);
        Encounter encounter = owned(encounterId, doctorId);
        if (!encounter.isOpen()) {
            throw AppException.conflict("Lần khám này đã được chốt.");
        }
        // hồ sơ đọc trước transaction để không giữ kết nối DB lúc gọi mạng; đọc lỗi thì ném 502 và không chốt gì
        IdentityClient.ProfileDetail profile = profileOf(encounter.patientProfileId);
        validateFacts(body.facts(), profile.longTermFacts());
        clinical.completeAppointment(encounter.appointmentId);
        return tx.execute(status -> {
            Encounter current = encounters.findById(encounterId).orElseThrow(() -> AppException.notFound("lần khám"));
            current.close(newReport(doctorName, body, buildSnapshot(profile, body)));
            encounters.save(current);
            return output(current.report);
        });
    }

    private FinalReport newReport(String doctorName, FinalizeInput body, Snapshot snapshot) {
        ReportSectionsInput s = body.reportSections();
        FinalReport report = new FinalReport();
        report.doctorName = doctorName;
        report.diagnosis = body.diagnosis().trim();
        report.diagnosisCode = body.diagnosisCode();
        report.notes = body.notes().trim();
        report.referenceCase = body.isReferenceCase();
        report.snapshot = json.writeValueAsString(snapshot);
        report.summary = s.summary();
        report.stage = s.stage();
        report.complications = s.complications();
        report.differential = s.differential();
        report.suggestedTests = s.suggestedTests();
        report.localTreatment = s.localTreatment();
        report.systemicTreatment = s.systemicTreatment();
        report.surgicalTreatment = s.surgicalTreatment();
        report.followUp = s.followUp();
        report.prognosis = s.prognosis();
        report.prevention = s.prevention();
        report.createdAt = Instant.now();
        return report;
    }

    private void validateFacts(List<FactInput> facts, List<IdentityClient.ProfileFact> rows) {
        Map<String, IdentityClient.ProfileFact> byId = rows.stream().collect(Collectors.toMap(IdentityClient.ProfileFact::id, Function.identity()));
        Set<String> keys = new HashSet<>();
        for (FactInput f : facts) {
            if (!keys.add(f.factType() + "|" + normalize(f.label()).toLowerCase())) {
                throw AppException.invalid("Có hai dữ kiện trùng loại và nhãn, hãy gộp lại thành một.");
            }
            if (f.sourceFactId() != null && !byId.containsKey(f.sourceFactId())) {
                throw AppException.invalid("Dữ kiện nguồn không còn hiệu lực hoặc không thuộc lần khám này, hãy tải lại form.");
            }
            if (f.sourceFactId() != null && !ClinicalCodes.LONG_TERM_FACT_TYPES.contains(f.factType())) {
                throw AppException.invalid("Dữ kiện lấy từ hồ sơ chỉ được là dị ứng, tiền sử hoặc thuốc đang dùng.");
            }
        }
    }

    private void validateInput(FinalizeInput body) {
        if (!ClinicalCodes.URGENCIES.contains(body.urgency())) {
            throw AppException.invalid("Mức khẩn cấp không hợp lệ.");
        }
        for (FactInput f : body.facts()) {
            if (!ClinicalCodes.FACT_TYPES.contains(f.factType()) && !"image_finding".equals(f.factType())) {
                throw AppException.invalid("Loại dữ kiện không hợp lệ: " + f.factType());
            }
        }
    }

    // ---------------------------------------------------------------- snapshot

    // dị ứng / tiền sử trong snapshot lấy từ dữ kiện dài hạn bác sĩ giữ lại lúc chốt
    private Snapshot buildSnapshot(IdentityClient.ProfileDetail profile, FinalizeInput body) {
        SnapshotProfile snapshotProfile = mapper.toSnapshotProfile(profile, joinLines(body.facts(), "allergy"), joinLines(body.facts(), "history"));
        Assessment assessment = new Assessment(body.reasoning().trim(), body.urgency(), body.instructions().stream().map(String::trim).filter(i -> !i.isEmpty()).toList(),
                body.description().trim());
        return new Snapshot(snapshotProfile, assessment);
    }

    private static String joinLines(List<FactInput> list, String type) {
        return list.stream().filter(f -> f.factType().equals(type))
                .map(f -> f.detail().isBlank() ? f.label().trim() : f.label().trim() + " (" + f.detail().trim() + ")")
                .collect(Collectors.joining("; "));
    }

    // ---------------------------------------------------------------- ghi nhận thăm khám ↔ dòng aggregate

    private Map<String, Object> clinicalNotesOf(Encounter encounter) {
        Map<String, Object> input = new LinkedHashMap<>(readMap(encounter.clinicalNotes) == null ? Map.of() : readMap(encounter.clinicalNotes));
        input.put("lesions", encounter.lesions.stream().map(l -> json.convertValue(new LesionInput(l.id, l.types, l.colors, l.surfaces, l.scale,
                l.shapes, l.borders, l.distribution, l.sites, l.length, l.width, l.diameter, l.other, l.count, l.palpation, l.depth, l.siteNotes), MAP)).toList());
        input.put("tests", encounter.tests.stream().map(t -> json.convertValue(new TestInput(t.id, t.name, t.specimen, t.site, t.date, t.result,
                t.description, t.findings, t.parameters.stream().map(p -> new TestParameterInput(p.name, p.value, p.unit, p.referenceRange, p.flag)).toList()),
                MAP)).toList());
        return input;
    }

    private static ExamLesion toLesion(LesionInput in) {
        ExamLesion lesion = new ExamLesion();
        lesion.types = listOrEmpty(in.types());
        lesion.colors = listOrEmpty(in.colors());
        lesion.surfaces = listOrEmpty(in.surfaces());
        lesion.scale = in.scale() == null ? "unknown" : in.scale();
        lesion.shapes = listOrEmpty(in.shape());
        lesion.borders = listOrEmpty(in.borders());
        lesion.distribution = listOrEmpty(in.distribution());
        lesion.sites = listOrEmpty(in.sites());
        lesion.siteNotes = in.siteNotes() == null ? Map.of() : in.siteNotes();
        lesion.length = textOrEmpty(in.length());
        lesion.width = textOrEmpty(in.width());
        lesion.diameter = textOrEmpty(in.diameter());
        lesion.count = textOrEmpty(in.count());
        lesion.palpation = listOrEmpty(in.palpation());
        lesion.depth = textOrEmpty(in.depth());
        lesion.other = textOrEmpty(in.other());
        return lesion;
    }

    private static TestResult toTest(TestInput in) {
        TestResult test = new TestResult();
        test.name = textOrEmpty(in.name());
        test.specimen = textOrEmpty(in.specimen());
        test.site = textOrEmpty(in.site());
        test.date = textOrEmpty(in.date());
        test.result = textOrEmpty(in.result());
        test.description = textOrEmpty(in.description());
        test.findings = listOrEmpty(in.findings());
        for (TestParameterInput p : in.parameters() == null ? List.<TestParameterInput>of() : in.parameters()) {
            TestParameter parameter = new TestParameter();
            parameter.name = textOrEmpty(p.name());
            parameter.value = textOrEmpty(p.value());
            parameter.unit = textOrEmpty(p.unit());
            parameter.referenceRange = textOrEmpty(p.referenceRange());
            parameter.flag = FLAGS.contains(p.flag()) ? p.flag() : "";
            test.addParameter(parameter);
        }
        return test;
    }

    // ---------------------------------------------------------------- đọc phiếu kết luận

    @Transactional(readOnly = true)
    public List<FinalReportItemOutput> listMine(String doctorId, String q) {
        List<FinalReport> mine = encounters.findReportsByDoctor(doctorId);
        Map<String, IdentityClient.ProfileDetail> profiles = identity.getProfiles(mine.stream().map(r -> r.encounter.patientProfileId).collect(Collectors.toSet()));
        String needle = q == null ? "" : q.trim().toLowerCase();
        List<FinalReportItemOutput> out = new ArrayList<>();
        for (FinalReport r : mine) {
            String profileId = r.encounter.patientProfileId;
            IdentityClient.ProfileDetail profile = profiles.get(profileId);
            String name = profile == null ? "" : profile.fullName();
            if (!needle.isEmpty() && !r.diagnosis.toLowerCase().contains(needle) && !name.toLowerCase().contains(needle)) {
                continue;
            }
            out.add(mapper.toItem(output(r), patientDto(profileId, profile, profile == null ? List.of() : profile.longTermFacts())));
        }
        return out;
    }

    @Transactional(readOnly = true)
    public List<FinalReportOutput> listForProfile(String profileId) {
        return encounters.findReportsByPatient(profileId).stream().map(this::output).toList();
    }

    @Transactional(readOnly = true)
    public List<PatientFinalReportOutput> listForPatient(String userId, String profileId) {
        identity.resolveProfile(userId, profileId).orElseThrow(() -> AppException.notFound("hồ sơ bệnh nhân"));
        return encounters.findReportsByPatient(profileId).stream().map(mapper::toPatientOutput).toList();
    }

    private FinalReportOutput output(FinalReport r) {
        Snapshot snapshot = r.snapshot == null ? null : json.readValue(r.snapshot, Snapshot.class);
        return mapper.toOutput(r, snapshot, imagesOf(r.encounter));
    }

    /** Hồ sơ hiển thị kèm dị ứng / tiền sử ghép từ dữ kiện dài hạn; identity không trả hồ sơ thì dùng tên chung. */
    private PatientProfileDto patientDto(String profileId, IdentityClient.ProfileDetail profile, List<IdentityClient.ProfileFact> longTerm) {
        String allergies = longTermText(longTerm, "allergy"), history = longTermText(longTerm, "history");
        if (profile == null) {
            return new PatientProfileDto(profileId, "Bệnh nhân", "", "male", "self", null, allergies, history);
        }
        return mapper.toPatient(profile, allergies, history);
    }

    private static String longTermText(List<IdentityClient.ProfileFact> facts, String type) {
        return facts.stream().filter(f -> type.equals(f.factType()))
                .map(f -> f.detail() == null || f.detail().isEmpty() ? f.label() : f.label() + " (" + f.detail() + ")").collect(Collectors.joining("; "));
    }

    // ---------------------------------------------------------------- tiện ích

    private Encounter owned(String encounterId, String doctorId) {
        Encounter encounter = encounters.findById(encounterId).orElseThrow(() -> AppException.notFound("lần khám"));
        if (!doctorId.equals(encounter.doctorId)) {
            throw AppException.forbidden("Lần khám này do bác sĩ khác phụ trách.");
        }
        return encounter;
    }

    private IdentityClient.ProfileDetail profileOf(String profileId) {
        IdentityClient.ProfileDetail profile = identity.getProfiles(List.of(profileId)).get(profileId);
        if (profile == null) {
            throw AppException.notFound("hồ sơ bệnh nhân " + profileId);
        }
        return profile;
    }

    private Map<String, Object> readMap(String text) {
        return text == null ? null : json.readValue(text, MAP);
    }

    private static String normalize(String text) {
        return String.join(" ", text.trim().split("\\s+"));
    }

    private static String textOrEmpty(String text) {
        return text == null ? "" : text;
    }

    private static List<String> listOrEmpty(List<String> list) {
        return list == null ? List.of() : list;
    }
}
