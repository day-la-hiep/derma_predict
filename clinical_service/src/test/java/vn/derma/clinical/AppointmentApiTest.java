package vn.derma.clinical;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Collection;
import java.util.Date;
import java.util.HashMap;
import vn.derma.clinical.service.AppointmentService;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import vn.derma.clinical.client.AiClient;
import vn.derma.clinical.client.ConsultationClient;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.client.PatientFactClient;
import vn.derma.clinical.service.AttachmentStore;

@SpringBootTest
@AutoConfigureMockMvc
class AppointmentApiTest {

    private static final String KEY = "derma-internal-key-change-in-production";
    private static final String SECRET = "derma-secret-key-change-in-production-datn-2026";

    @Autowired
    MockMvc mvc;
    @Autowired
    ObjectMapper json;
    @Autowired
    vn.derma.clinical.repository.AppointmentRepository appointments;
    @Autowired
    AppointmentService service;
    @MockitoBean
    ConsultationClient consultation;
    @MockitoBean
    IdentityClient identity;
    @MockitoBean
    AttachmentStore store;
    @MockitoBean
    PatientFactClient patientFacts;
    @MockitoBean
    AiClient ai;

    @BeforeEach
    void setUp() {
        reset(consultation, identity, store, patientFacts, ai);
        PatientFactFixtures.stub(patientFacts);
        when(consultation.getMessages(any())).thenAnswer(i -> {
            Map<String, ConsultationClient.MessageInfo> out = new HashMap<>();
            ((Collection<String>) i.getArgument(0)).forEach(id -> out.put(id, new ConsultationClient.MessageInfo(id, "c", "patient", "Ngứa về đêm", "2026-01-01T00:00:00Z", List.of())));
            return out;
        });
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

    IdentityClient.ProfileDetail detail(String id) {
        return new IdentityClient.ProfileDetail(id, id.substring(3), "Nguyễn Văn A", "2000-01-01", "male", "self", null);
    }

    String token(String userId, String role) throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder().subject(userId).claim("role", role).claim("type", "access")
                .expirationTime(Date.from(Instant.now().plusSeconds(600))).build();
        SignedJWT jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), claims);
        jwt.sign(new MACSigner(SECRET.getBytes(StandardCharsets.UTF_8)));
        return jwt.serialize();
    }

    ResultActions call(MockHttpServletRequestBuilder request, String bearer, Object body) throws Exception {
        request.header("Authorization", "Bearer " + bearer);
        if (body != null) {
            request.contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body));
        }
        return mvc.perform(request);
    }

    JsonNode data(ResultActions result) throws Exception {
        return json.readTree(result.andReturn().getResponse().getContentAsString()).get("data");
    }

    /** Tạo đợt bệnh có giả thuyết cho hồ sơ của user qua apply-turn, trả về id đợt. */
    String seedEpisode(String user, boolean withHypothesis) throws Exception {
        Map<String, Object> body = new HashMap<>();
        body.put("conversation_id", "conv-" + user);
        body.put("message_id", "m1");
        body.put("patient_profile_id", "pp-" + user);
        // agent không còn gửi fact cho clinical (fact ghi vào graph); nếu có gửi thì bị bỏ qua
        body.put("facts", List.of(Map.of("fact_type", "symptom", "template_label", "Ngứa", "detail", "về đêm", "body_site", "tay", "source_messages", List.of("m1"))));
        // đợt không giả thuyết chỉ còn tạo được khi giả thuyết bị loại (mã sai): fact không còn mở đợt
        body.put("hypotheses", !withHypothesis ? List.of(Map.of("disease", "Sai mã", "code", "KhongCoMa", "body_site", "tay", "confidence", "cao")) : List.of(Map.of("disease", "Chàm", "code", "Eczema", "body_site", "tay", "confidence", "cao",
                "evidence", List.of(Map.of("source", "chat", "text", "ngứa đêm", "ref", Map.of("document_id", "doc1", "chunk_id", "c1", "page_start", 12, "page_end", 13))),
                "missing", List.of("tiền sử"))));
        body.put("image_predictions", List.of());
        mvc.perform(post("/internal/episodes/apply-turn").header("X-Internal-Key", KEY).contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body)))
                .andExpect(status().isOk());
        JsonNode episodes = data(call(get("/api/v1/patient-profiles/pp-" + user + "/episodes"), token(user, "patient"), null).andExpect(status().isOk()));
        return episodes.get(0).get("id").asText();
    }

    Map<String, Object> book(String user, String episodeId, long secondsFromNow) {
        return book(user, episodeId, secondsFromNow, "doc-1");
    }

    private static final java.util.concurrent.atomic.AtomicInteger NEXT_SLOT = new java.util.concurrent.atomic.AtomicInteger();

    /** Mỗi lần gọi một ca chưa dùng (từ ngày mai) để các test không tranh suất của cùng bác sĩ. */
    static Instant freshSlot() {
        int n = NEXT_SLOT.getAndIncrement();
        List<java.time.LocalTime> starts = AppointmentService.SHIFT_STARTS;
        return java.time.LocalDate.now(AppointmentService.CLINIC_ZONE).plusDays(1 + n / starts.size()).atTime(starts.get(n % starts.size()))
                .atZone(AppointmentService.CLINIC_ZONE).toInstant();
    }

    /** `secondsFromNow` âm = giờ đã qua; dương = một ca mới chưa ai đặt. */
    Map<String, Object> book(String user, String episodeId, long secondsFromNow, String doctorId) {
        Instant when = secondsFromNow < 0 ? Instant.now().plusSeconds(secondsFromNow) : freshSlot();
        Map<String, Object> body = new HashMap<>(Map.of("patient_profile_id", "pp-" + user, "doctor_id", doctorId,
                "scheduled_at", when.toString(), "reason", "Nổi mảng đỏ ngứa ở khuỷu tay 3 ngày"));
        if (episodeId != null) {
            body.put("episode_id", episodeId);
        }
        return body;
    }

    @Test
    void patientBooksWithoutChatAndDoctorSeesAiIntakeFactsThenExamCreatesEpisode() throws Exception {
        when(ai.extractFactsFromDescription(anyString(), any(), org.mockito.ArgumentMatchers.eq("patient")))
                .thenReturn(List.of(new AiClient.DescribedFact("lesion", "Mảng đỏ", "ngứa", "khuỷu tay", "3 ngày")));
        String user = "ap-nochat";
        JsonNode booked = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, null, 3600)).andExpect(status().isCreated()));
        String id = booked.get("id").asText();
        assertEquals("doc-1", booked.get("doctor_id").asText());
        // màn bệnh nhân không có dữ kiện AI
        assertEquals(null, booked.get("intake_facts"));

        String doctor = token("doc-1", "doctor");
        JsonNode detail = data(call(get("/api/v1/doctor/appointments/" + id), doctor, null).andExpect(status().isOk()));
        for (int i = 0; i < 50 && detail.get("intake_facts").isEmpty(); i++) {
            Thread.sleep(100); // AI trích ở luồng riêng sau khi commit
            detail = data(call(get("/api/v1/doctor/appointments/" + id), doctor, null));
        }
        assertEquals("Mảng đỏ", detail.get("intake_facts").get(0).get("template_label").asText());
        assertEquals(true, detail.get("episode").isNull());
        // danh sách khi mọi lịch đều chưa gắn đợt
        call(get("/api/v1/appointments"), token(user, "patient"), null).andExpect(status().isOk());
        call(get("/api/v1/doctor/appointments"), doctor, null).andExpect(status().isOk());

        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isOk());
        JsonNode started = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals("nhieu_vung", started.get("episode").get("body_site").asText());
        assertEquals("in_exam", started.get("episode").get("status").asText());
    }

    @Test
    void appointmentNotCheckedInByShiftEndBecomesNoShowAutomatically() throws Exception {
        java.time.LocalDate yesterday = java.time.LocalDate.now(AppointmentService.CLINIC_ZONE).minusDays(1);
        vn.derma.clinical.entity.Appointment missed = new vn.derma.clinical.entity.Appointment();
        missed.patientProfileId = "pp-ap-miss";
        missed.doctorId = "doc-1";
        missed.scheduledAt = yesterday.atTime(8, 0).atZone(AppointmentService.CLINIC_ZONE).toInstant();
        missed.createdAt = Instant.now();
        String missedId = appointments.save(missed).id;
        String upcoming = data(call(post("/api/v1/appointments"), token("ap-miss", "patient"), book("ap-miss", null, 3600))).get("id").asText();

        service.markMissedShifts();
        assertEquals("no_show", appointments.findById(missedId).orElseThrow().status);
        assertEquals("confirmed", appointments.findById(upcoming).orElseThrow().status);
        // không còn API đánh dấu vắng bằng tay; lịch đã quá ca cũng không check-in được
        call(post("/api/v1/reception/appointments/" + upcoming + "/no-show"), token("rec-1", "receptionist"), null).andExpect(status().is4xxClientError());
        call(post("/api/v1/doctor/appointments/" + upcoming + "/no-show"), token("doc-1", "doctor"), null).andExpect(status().is4xxClientError());
        call(post("/api/v1/reception/appointments/" + missedId + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isConflict());
    }

    @Test
    void bookingRequiresAnExistingDoctorAndADescription() throws Exception {
        String user = "ap-nodoc";
        when(identity.getUser("ghost")).thenReturn(Optional.empty());
        call(post("/api/v1/appointments"), token(user, "patient"), book(user, null, 3600, "ghost")).andExpect(status().isNotFound());
        Map<String, Object> noReason = book(user, null, 3600);
        noReason.put("reason", " ");
        call(post("/api/v1/appointments"), token(user, "patient"), noReason).andExpect(status().isUnprocessableEntity());
    }

    @Test
    void receptionChecksInOnlyConfirmedAppointmentsAndOnlyReceptionistsMayDoIt() throws Exception {
        String user = "ap-rec";
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, null, 3600))).get("id").asText();
        String receptionist = token("rec-1", "receptionist");
        // đặt xong là lịch đã hẹn, không cần bác sĩ xác nhận
        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("doc-1", "doctor"), null).andExpect(status().isForbidden());
        String farEnd = Instant.now().plusSeconds(90L * 24 * 3600).toString();
        call(get("/api/v1/reception/appointments").param("start", Instant.now().toString()).param("end", Instant.now().plusSeconds(400L * 24 * 3600).toString()),
                receptionist, null).andExpect(status().isUnprocessableEntity());
        call(get("/api/v1/reception/appointments").param("start", Instant.now().toString()).param("end", farEnd), receptionist, null).andExpect(status().isOk())
                .andExpect(jsonPath("$.data[?(@.id=='" + id + "')].reason").value(""));
        call(post("/api/v1/reception/appointments/" + id + "/check-in"), receptionist, null).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("checked_in")).andExpect(jsonPath("$.data.checked_in_at").isNotEmpty());
        call(get("/api/v1/reception/appointments").param("start", Instant.now().toString()), token(user, "patient"), null).andExpect(status().isForbidden());
    }

    @Test
    void shiftHoldsCapacitySeatsAndMisalignedTimeIsRejected() throws Exception {
        String user = "ap-slot", bearer = token(user, "patient");
        Map<String, Object> first = book(user, null, 3600, "doc-slot");
        Instant shift = Instant.parse((String) first.get("scheduled_at"));
        String lastId = "";
        for (int i = 0; i < AppointmentService.SHIFT_CAPACITY; i++) {
            lastId = data(call(post("/api/v1/appointments"), bearer, first).andExpect(status().isCreated())).get("id").asText();
        }
        String date = shift.atZone(AppointmentService.CLINIC_ZONE).toLocalDate().toString();
        JsonNode slots = data(call(get("/api/v1/appointments/slots").param("date", date), bearer, null).andExpect(status().isOk()));
        assertEquals(AppointmentService.SHIFT_STARTS.size(), slots.size());
        for (JsonNode slot : slots) {
            // chỉ bác sĩ này, đúng ca này là đủ suất; bác sĩ khác cùng ca vẫn còn
            boolean isShift = Instant.parse(slot.get("start").asText()).equals(shift);
            assertEquals(isShift ? "[\"doc-slot\"]" : "[]", slot.get("full_doctor_ids").toString());
        }

        call(post("/api/v1/appointments"), bearer, first).andExpect(status().isConflict());
        // huỷ một lịch thì trả lại suất
        call(post("/api/v1/appointments/" + lastId + "/cancel"), bearer, Map.of("reason", "Bận")).andExpect(status().isOk());
        call(post("/api/v1/appointments"), bearer, first).andExpect(status().isCreated());

        Map<String, Object> misaligned = new HashMap<>(first);
        misaligned.put("scheduled_at", shift.plusSeconds(1800).toString());
        call(post("/api/v1/appointments"), bearer, misaligned).andExpect(status().isUnprocessableEntity());
    }

    @Test
    void patientBooksThenCannotBookTwiceAndCanCancelAndRebook() throws Exception {
        String user = "ap-book", episode = seedEpisode(user, true);
        String bearer = token(user, "patient");
        call(post("/api/v1/appointments"), bearer, book(user, episode, -60)).andExpect(status().isUnprocessableEntity());
        String id = data(call(post("/api/v1/appointments"), bearer, book(user, episode, 3600)).andExpect(status().isCreated())).get("id").asText();
        call(post("/api/v1/appointments"), bearer, book(user, episode, 7200)).andExpect(status().isUnprocessableEntity());
        call(get("/api/v1/appointments"), bearer, null).andExpect(jsonPath("$.data[0].status").value("confirmed")).andExpect(jsonPath("$.data[0].body_site_label").exists());

        call(post("/api/v1/appointments/" + id + "/cancel"), bearer, Map.of("reason", "bận")).andExpect(status().isOk()).andExpect(jsonPath("$.data.status").value("cancelled"));
        call(post("/api/v1/appointments/" + id + "/cancel"), bearer, Map.of("reason", "bận")).andExpect(status().isConflict());
        call(post("/api/v1/appointments"), bearer, book(user, episode, 7200)).andExpect(status().isCreated());
    }

    @Test
    void strangerCannotUseSomeoneElsesProfileOrAppointment() throws Exception {
        String user = "ap-own", episode = seedEpisode(user, true);
        call(get("/api/v1/patient-profiles/pp-" + user + "/episodes"), token("stranger", "patient"), null).andExpect(status().isNotFound());
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, episode, 3600))).get("id").asText();
        call(post("/api/v1/appointments/" + id + "/cancel"), token("stranger", "patient"), Map.of("reason", "x")).andExpect(status().isNotFound());
        call(get("/api/v1/doctor/appointments"), token(user, "patient"), null).andExpect(status().isForbidden());
    }

    @Test
    void graphUnavailableFailsLoudlyInsteadOfShowingARecordWithoutAllergies() throws Exception {
        String user = "ap-down", episode = seedEpisode(user, true);
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, episode, 3600, "doc-down"))).get("id").asText();
        org.mockito.Mockito.doThrow(vn.derma.clinical.common.AppException.badGateway("Chưa kết nối được hệ thống tri thức")).when(patientFacts).getLongTerm(any());
        call(get("/api/v1/doctor/appointments"), token("doc-down", "doctor"), null).andExpect(status().isBadGateway());
        call(get("/api/v1/doctor/appointments/" + id), token("doc-down", "doctor"), null).andExpect(status().isBadGateway());
    }

    @Test
    void doctorSeesBookedCaseStartsEncounterAndLocksEpisode() throws Exception {
        String user = "ap-doc", episode = seedEpisode(user, true);
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, episode, 3600))).get("id").asText();
        String doctor = token("doc-1", "doctor");

        call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isConflict());
        JsonNode confirmed = data(call(get("/api/v1/doctor/appointments/" + id), doctor, null).andExpect(status().isOk()));
        assertEquals("confirmed", confirmed.get("status").asText());
        assertEquals("BS doc-1", confirmed.get("doctor_name").asText());
        assertEquals("Chàm", confirmed.get("top_hypothesis").asText());
        assertNotNull(confirmed.get("episode").get("summary").asText());
        assertEquals(1, confirmed.get("long_term_facts").size());
        // dữ kiện theo tổn thương đọc từ graph (không phải bảng của clinical), kèm vị trí và tin nguồn theo `source_message_id`
        JsonNode itch = confirmed.get("episode").get("facts").get(0);
        assertEquals(1, confirmed.get("episode").get("facts").size());
        assertEquals("Ngứa về đêm", itch.get("source_messages").get(0).get("content").asText());
        assertEquals("khuỷu tay", itch.get("site_text").asText());
        assertEquals(true, itch.get("present").asBoolean());
        assertEquals(0, confirmed.get("long_term_facts").get(0).get("source_messages").size());

        // bác sĩ khác không đụng được lịch đã có người phụ trách
        call(post("/api/v1/doctor/appointments/" + id + "/cancel"), token("doc-2", "doctor"), Map.of("reason", "x")).andExpect(status().isForbidden());

        // chưa check-in thì chưa khám được
        call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isConflict());
        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isOk());
        JsonNode started = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals("in_progress", started.get("status").asText());
        assertNotNull(started.get("encounter_id").asText());
        // kênh theo dõi mở sau khi commit lúc bắt đầu khám
        verify(consultation).openFollowupChannel(started.get("encounter_id").asText(), started.get("patient").get("id").asText(), "doc-1");
        assertEquals(true, started.get("episode").get("hypotheses_locked").asBoolean());

        // huỷ tiếp nhận: về "đã check-in", mở khoá giả thuyết; tiếp nhận lại dùng đúng lần khám cũ
        call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), token("doc-2", "doctor"), null).andExpect(status().isForbidden());
        JsonNode reverted = data(call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), doctor, null).andExpect(status().isOk()));
        assertEquals("checked_in", reverted.get("status").asText());
        assertEquals(false, reverted.get("episode").get("hypotheses_locked").asBoolean());
        call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), doctor, null).andExpect(status().isConflict());
        JsonNode restarted = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals(started.get("encounter_id").asText(), restarted.get("encounter_id").asText());
        // truy vết trích dẫn: `ref` của bằng chứng đi nguyên vẹn ra API bác sĩ
        JsonNode ref = started.get("episode").get("hypotheses").get(0).get("evidence").get(0).get("ref");
        assertEquals("doc1", ref.get("document_id").asText());
        assertEquals(13, ref.get("page_end").asInt());
        call(post("/api/v1/doctor/appointments/" + id + "/cancel"), doctor, Map.of("reason", "x")).andExpect(status().isConflict());

        call(get("/api/v1/doctor/appointments"), doctor, null).andExpect(status().isOk()).andExpect(jsonPath("$.data[?(@.id=='" + id + "')].status").value("in_progress"));
        call(get("/api/v1/doctor/appointments").param("status", "confirmed").param("start", "2000-01-01T00:00:00Z"), doctor, null).andExpect(status().isOk());
    }
}
