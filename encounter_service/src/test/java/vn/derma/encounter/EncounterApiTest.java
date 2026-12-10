package vn.derma.encounter;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.never;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Collection;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.springframework.mock.web.MockMultipartFile;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.AbstractMockHttpServletRequestBuilder;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import vn.derma.encounter.client.ClinicalClient;
import vn.derma.encounter.common.AppException;
import vn.derma.encounter.client.IdentityClient;
import vn.derma.encounter.service.AttachmentStore;

@SpringBootTest
@AutoConfigureMockMvc
class EncounterApiTest {

    private static final String KEY = "derma-internal-key-change-in-production";
    private static final String SECRET = "derma-secret-key-change-in-production-datn-2026";

    @Autowired
    MockMvc mvc;
    @Autowired
    ObjectMapper json;
    @MockitoBean
    IdentityClient identity;
    @MockitoBean
    AttachmentStore store;
    @MockitoBean
    ClinicalClient clinical;
    @Autowired
    vn.derma.encounter.repository.EncounterRepository encounters;

    @BeforeEach
    void setUp() {
        reset(identity, store, clinical);
        when(store.presignedUrl(anyString())).thenAnswer(i -> "http://minio/" + i.getArgument(0));
        // hồ sơ pp-<user>; user "stranger" không sở hữu hồ sơ nào
        when(identity.resolveProfile(anyString(), any())).thenAnswer(i -> {
            String user = i.getArgument(0), profile = i.getArgument(1);
            boolean own = profile == null || profile.equals("pp-" + user);
            return own ? Optional.of(new IdentityClient.ProfileRef("pp-" + user, user, "Bệnh nhân")) : Optional.<IdentityClient.ProfileRef>empty();
        });
        when(identity.listProfilesOfUser(anyString())).thenAnswer(i -> List.of(detail("pp-" + i.getArgument(0))));
        when(identity.getProfiles(any())).thenAnswer(i -> {
            Map<String, IdentityClient.ProfileDetail> out = new HashMap<>();
            ((Collection<String>) i.getArgument(0)).forEach(id -> out.put(id, detail(id)));
            return out;
        });
        when(identity.getUser(anyString())).thenAnswer(i -> Optional.of(new IdentityClient.UserRef(i.getArgument(0), "BS " + i.getArgument(0), "doctor")));
    }

    /** Hồ sơ identity giữ dữ kiện lâu dài: một dị ứng và một tiền sử. */
    IdentityClient.ProfileDetail detail(String id) {
        return new IdentityClient.ProfileDetail(id, id.substring(3), "Nguyễn Văn A", "2000-01-01", "male", "self", null,
                List.of(new IdentityClient.ProfileFact("f-allergy", "allergy", "Penicillin", "phát ban", null),
                        new IdentityClient.ProfileFact("f-history", "history", "Viêm da cơ địa", "", null)));
    }

    String token(String userId, String role) throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder().subject(userId).claim("role", role).claim("type", "access")
                .expirationTime(Date.from(Instant.now().plusSeconds(600))).build();
        SignedJWT jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), claims);
        jwt.sign(new MACSigner(SECRET.getBytes(StandardCharsets.UTF_8)));
        return jwt.serialize();
    }

    ResultActions call(AbstractMockHttpServletRequestBuilder<?> request, String bearer, Object body) throws Exception {
        request.header("Authorization", "Bearer " + bearer);
        if (body != null) {
            request.contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body));
        }
        return mvc.perform(request);
    }

    JsonNode data(ResultActions result) throws Exception {
        return json.readTree(result.andReturn().getResponse().getContentAsString()).get("data");
    }

    Map<String, Object> form(JsonNode draftFacts, String code) {
        Map<String, Object> body = new HashMap<>();
        body.put("diagnosis", "Chàm thể tạng");
        body.put("notes", "theo dõi");
        body.put("is_reference_case", true);
        body.put("reasoning", "ngứa đêm, mảng đỏ");
        body.put("description", "Mảng đỏ bờ rõ ở khuỷu tay, bệnh nhân ngứa liên tục.");
        body.put("urgency", "monitor");
        body.put("instructions", List.of("Bôi kem dưỡng ẩm", " "));
        // bác sĩ giữ nguyên dữ kiện AI ghi nhận; dị ứng / tiền sử trong snapshot ghép từ các dữ kiện này
        List<Map<String, Object>> facts = new java.util.ArrayList<>();
        for (JsonNode f : draftFacts) {
            facts.add(Map.of("source_fact_id", f.get("source_fact_id").asText(), "fact_type", f.get("fact_type").asText(), "label", f.get("label").asText(),
                    "detail", f.get("detail").asText()));
        }
        body.put("facts", facts);
        body.put("report_sections", Map.of("summary", "Mảng đỏ ngứa khuỷu tay", "local_treatment", "Bôi corticoid nhóm trung bình"));
        if (code != null) {
            body.put("diagnosis_code", code);
        }
        return body;
    }

    private static final java.util.concurrent.atomic.AtomicInteger NEXT = new java.util.concurrent.atomic.AtomicInteger();

    /** Clinical mở lần khám cho một lịch đã check-in; trả {mã lịch, mã lần khám}. */
    String[] startEncounter(String user, String doctor) throws Exception {
        String doctorId = SignedJWT.parse(doctor).getJWTClaimsSet().getSubject();
        String appointment = "ap-" + NEXT.incrementAndGet();
        Map<String, Object> body = Map.of("appointment_id", appointment, "patient_profile_id", "pp-" + user, "doctor_id", doctorId);
        mvc.perform(post("/internal/encounters").contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body))).andExpect(status().isForbidden());
        String encounter = json.readTree(mvc.perform(post("/internal/encounters").header("X-Internal-Key", KEY).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(body))).andExpect(status().isOk()).andReturn().getResponse().getContentAsString()).get("data").get("id").asText();
        // clinical gọi lại khi tiếp nhận lại: cùng lịch thì cùng lần khám
        String again = json.readTree(mvc.perform(post("/internal/encounters").header("X-Internal-Key", KEY).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(body))).andReturn().getResponse().getContentAsString()).get("data").get("id").asText();
        assertEquals(encounter, again);
        return new String[] { appointment, encounter };
    }

    @Test
    void encounterFinalizePreservesProfileFactsInReportSnapshot() throws Exception {
        String user = "fin-enc";
        String patient = token(user, "patient"), doctor = token("doc-f", "doctor");
        String[] started = startEncounter(user, doctor);
        String appointment = started[0], encounter = started[1];

        JsonNode draft = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null).andExpect(status().isOk()));
        assertEquals(2, draft.get("facts").size());
        assertEquals(true, draft.get("diagnosis_options").size() > 5);
        assertEquals("Penicillin", draft.get("facts").get(0).get("label").asText());

        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(draft.get("facts"), null)).andExpect(status().isUnprocessableEntity());
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), token("doc-khac", "doctor"), form(draft.get("facts"), "Eczema")).andExpect(status().isForbidden());
        JsonNode report = data(call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(draft.get("facts"), "Eczema")).andExpect(status().isCreated()));

        assertEquals("Eczema", report.get("diagnosis_code").asText());
        assertEquals(true, report.get("is_reference_case").asBoolean());
        // snapshot không còn danh sách dữ kiện; báo cáo đọc theo 10 mục trong notes
        assertEquals(false, report.get("snapshot").has("clinical_facts"));
        assertEquals("Mảng đỏ bờ rõ ở khuỷu tay, bệnh nhân ngứa liên tục.", report.get("snapshot").get("assessment").get("description").asText());
        assertEquals("Penicillin (phát ban)", report.get("snapshot").get("patient_profile").get("allergies").asText());
        assertEquals(1, report.get("snapshot").get("assessment").get("instructions").size());
        // các mục kết luận lưu thành cột của phiếu
        var stored = encounters.findReportsByPatient("pp-" + user).getFirst();
        assertEquals("Bôi corticoid nhóm trung bình", stored.localTreatment);
        assertEquals("Mảng đỏ ngứa khuỷu tay", stored.summary);

        // chốt báo clinical đóng lịch hẹn; hồ sơ đã có dữ liệu khám nên identity không cho xoá
        verify(clinical, times(1)).completeAppointment(appointment);
        mvc.perform(get("/internal/patients/pp-" + user + "/has-data").header("X-Internal-Key", KEY)).andExpect(jsonPath("$.data.has_data").value(true));
        mvc.perform(get("/internal/patients/pp-khong-co/has-data").header("X-Internal-Key", KEY)).andExpect(jsonPath("$.data.has_data").value(false));
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(draft.get("facts"), "Eczema")).andExpect(status().isConflict());

        // lịch sử: bác sĩ, bệnh nhân (không lộ cờ nội bộ) và danh sách cho knowledge
        call(get("/api/v1/doctor/final-reports").param("q", "chàm"), doctor, null).andExpect(jsonPath("$.data[0].patient.full_name").value("Nguyễn Văn A"));
        call(get("/api/v1/doctor/final-reports").param("q", "khong-co-gi"), doctor, null).andExpect(jsonPath("$.data.length()").value(0));
        call(get("/api/v1/patient-profiles/pp-" + user + "/final-reports"), patient, null).andExpect(jsonPath("$.data[0].is_reference_case").doesNotExist())
                .andExpect(jsonPath("$.data[0].diagnosis").value("Chàm thể tạng"));
        call(get("/api/v1/doctor/patient-profiles/pp-" + user + "/final-reports"), doctor, null).andExpect(jsonPath("$.data[0].encounter_id").value(encounter));
        mvc.perform(get("/internal/final-reports").header("X-Internal-Key", KEY)).andExpect(status().isNotFound());
    }

    @Test
    void descriptionAndReasoningAreRequiredBeforeCallingAi() throws Exception {
        String doctor = token("doc-req", "doctor");
        String encounter = startEncounter("fin-req", doctor)[1];
        JsonNode draft = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null).andExpect(status().isOk()));

        Map<String, Object> noDescription = form(draft.get("facts"), "Eczema");
        noDescription.put("description", "  ");
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, noDescription).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail").value(org.hamcrest.Matchers.containsString("Mô tả của bác sĩ là bắt buộc")));
        Map<String, Object> noReasoning = form(draft.get("facts"), "Eczema");
        noReasoning.remove("reasoning");
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, noReasoning).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail").value(org.hamcrest.Matchers.containsString("Cơ sở nhận định là bắt buộc")));
        Map<String, Object> noDiagnosis = form(draft.get("facts"), "Eczema");
        noDiagnosis.put("diagnosis", "");
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, noDiagnosis).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail").value(org.hamcrest.Matchers.containsString("Nhận định là bắt buộc")));
    }

    @Test
    void graphFailureDoesNotFinalizeAndNothingIsSnapshotted() throws Exception {
        String user = "fin-graph";
        String doctor = token("doc-graph", "doctor");
        String encounter = startEncounter(user, doctor)[1];
        JsonNode draft = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null).andExpect(status().isOk()));

        org.mockito.Mockito.doThrow(AppException.badGateway("Chưa kết nối được dịch vụ hồ sơ")).when(identity).getProfiles(any());
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(draft.get("facts"), "Eczema")).andExpect(status().isBadGateway());
        assertEquals(0, encounters.findReportsByDoctor("doc-graph").size());
        verify(clinical, never()).completeAppointment(anyString());

        // graph phục hồi thì chốt lại được
        org.mockito.Mockito.doAnswer(i -> {
            Map<String, IdentityClient.ProfileDetail> out = new HashMap<>();
            ((Collection<String>) i.getArgument(0)).forEach(id -> out.put(id, detail(id)));
            return out;
        }).when(identity).getProfiles(any());
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(draft.get("facts"), "Eczema")).andExpect(status().isCreated());
    }

    @Test
    void staleSourceFactIsRejectedSoTheFormMustBeReloaded() throws Exception {
        String user = "fin-stale";
        String doctor = token("doc-stale", "doctor");
        String encounter = startEncounter(user, doctor)[1];
        JsonNode draft = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null).andExpect(status().isOk()));
        Map<String, Object> body = form(draft.get("facts"), "Eczema");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> facts = (List<Map<String, Object>>) body.get("facts");
        Map<String, Object> first = new HashMap<>(facts.get(0));
        first.put("source_fact_id", "khong-con-trong-graph");
        facts.set(0, first);
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, body).andExpect(status().isUnprocessableEntity());
    }

    @Test
    void clinicalNotesAreKeptPerEncounterAndBecomesTheFinalReport() throws Exception {
        String user = "fin-draft";
        String doctor = token("doc-draft", "doctor");
        String encounter = startEncounter(user, doctor)[1];
        String url = "/api/v1/doctor/encounters/" + encounter + "/clinical-notes";

        call(get(url), doctor, null).andExpect(status().isOk()).andExpect(jsonPath("$.data.clinical_notes").doesNotExist());
        Map<String, Object> input = Map.of("lesions", List.of(Map.of("id", "l1", "types", List.of("Lesion:plaque"), "siteNotes",
                Map.of("BodySite:face", Map.of("detail", "trán", "laterality", "")))),
                "tests", List.of(Map.of("id", "t1", "name", "Công thức máu", "result", "bất thường", "findings", List.of("TestResult:abnormal"),
                        "parameters", List.of(Map.of("name", "Bạch cầu", "value", "12.5", "unit", "G/L", "referenceRange", "4-10", "flag", "high"),
                                Map.of("name", "Tiểu cầu", "value", "250", "unit", "G/L", "referenceRange", "150-400", "flag", "lạ")))), "impression", "nghĩ chàm");
        call(put(url), token("doc-khac", "doctor"), Map.of("clinical_notes", input)).andExpect(status().isForbidden());
        Map<String, Object> output = Map.of("conclusion", Map.of("diagnosisCode", "OTHER", "value", Map.of("reasoning", "đang biện luận", "diagnosis", "")),
                "instructions", "tập trung chăm sóc", "generated", Map.of("reasoning", "gợi ý ban đầu"));
        call(put(url), doctor, Map.of("clinical_notes", input, "report_output", output)).andExpect(status().isOk());
        call(get(url), doctor, null).andExpect(jsonPath("$.data.report_output.conclusion.value.reasoning").value("đang biện luận"))
                .andExpect(jsonPath("$.data.report_output.instructions").value("tập trung chăm sóc"))
                // tổn thương và xét nghiệm đọc lại từ bảng riêng, trả đúng dạng form của FE
                .andExpect(jsonPath("$.data.clinical_notes.lesions[0].types[0]").value("Lesion:plaque"))
                .andExpect(jsonPath("$.data.clinical_notes.lesions[0].siteNotes['BodySite:face'].detail").value("trán"))
                .andExpect(jsonPath("$.data.clinical_notes.tests[0].findings[0]").value("TestResult:abnormal"))
                // chỉ số xét nghiệm lưu thành dòng con; cờ không hợp lệ thành rỗng
                .andExpect(jsonPath("$.data.clinical_notes.tests[0].parameters[0].referenceRange").value("4-10"))
                .andExpect(jsonPath("$.data.clinical_notes.tests[0].parameters[0].flag").value("high"))
                .andExpect(jsonPath("$.data.clinical_notes.tests[0].parameters[1].flag").value(""))
                .andExpect(jsonPath("$.data.clinical_notes.impression").value("nghĩ chàm"));
        // lưu lần hai ghi đè cùng dòng nháp; khoá trong clinical_notes giữ nguyên dạng FE gửi
        call(put(url), doctor, Map.of("clinical_notes", Map.of("impression", "nghĩ vảy nến"))).andExpect(status().isOk());
        call(get(url), doctor, null).andExpect(jsonPath("$.data.clinical_notes.impression").value("nghĩ vảy nến"))
                .andExpect(jsonPath("$.data.updated_at").exists())
                .andExpect(jsonPath("$.data.report_output.generated.reasoning").value("gợi ý ban đầu"))
                .andExpect(jsonPath("$.data.clinical_notes.lesions.length()").value(0));
        // nháp không hiện trong danh sách báo cáo
        call(get("/api/v1/doctor/final-reports"), doctor, null).andExpect(jsonPath("$.data.length()").value(0));

        JsonNode facts = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null)).get("facts");
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(facts, "Eczema")).andExpect(status().isCreated());
        call(get("/api/v1/doctor/final-reports"), doctor, null).andExpect(jsonPath("$.data.length()").value(1));
        // báo cáo chốt giữ dữ kiện nhập; lần khám đóng thì không lưu nháp nữa
        call(get(url), doctor, null).andExpect(jsonPath("$.data.clinical_notes.impression").value("nghĩ vảy nến"));
        call(put(url), doctor, Map.of("clinical_notes", input)).andExpect(status().isConflict());
    }

    @Test
    void examImagesBelongToTheEncounterAndAreShownInTheFinalReport() throws Exception {
        String doctor = token("doc-img", "doctor");
        String encounter = startEncounter("img-user", doctor)[1];
        String url = "/api/v1/doctor/encounters/" + encounter + "/images";
        MockMultipartFile jpeg = new MockMultipartFile("file", "tran.jpg", "image/jpeg", new byte[] {1, 2, 3});

        call(multipart(url).file(jpeg), token("doc-khac", "doctor"), null).andExpect(status().isForbidden());
        call(multipart(url).file(new MockMultipartFile("file", "a.gif", "image/gif", new byte[] {1})), doctor, null).andExpect(status().isBadRequest());
        String first = data(call(multipart(url).file(jpeg), doctor, null).andExpect(status().isCreated())).get("id").asText();
        call(multipart(url).file(jpeg), doctor, null).andExpect(status().isCreated());
        call(multipart(url).file(jpeg), doctor, null).andExpect(status().isCreated());
        // tối đa 3 ảnh mỗi lần khám
        call(multipart(url).file(jpeg), doctor, null).andExpect(status().isUnprocessableContent());
        verify(store, times(3)).put(org.mockito.ArgumentMatchers.startsWith("encounter/" + encounter + "/"), any(), anyString());

        call(delete(url + "/" + first), doctor, null).andExpect(status().isNoContent());
        call(get("/api/v1/doctor/encounters/" + encounter + "/clinical-notes"), doctor, null).andExpect(jsonPath("$.data.images.length()").value(2));

        JsonNode facts = data(call(get("/api/v1/doctor/encounters/" + encounter + "/finalize-draft"), doctor, null)).get("facts");
        call(post("/api/v1/doctor/encounters/" + encounter + "/finalize"), doctor, form(facts, "Eczema")).andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.images.length()").value(2));
        call(multipart(url).file(jpeg), doctor, null).andExpect(status().isConflict());
    }
}
