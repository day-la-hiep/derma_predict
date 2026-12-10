package vn.derma.clinical;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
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
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.request.AbstractMockHttpServletRequestBuilder;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.client.EncounterClient;
import vn.derma.clinical.service.ClinicalService;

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
    ClinicalService service;
    @MockitoBean
    IdentityClient identity;
    @MockitoBean
    EncounterClient encounters;
    @MockitoBean
    vn.derma.clinical.service.AttachmentStore store;

    @BeforeEach
    void setUp() {
        reset(identity, encounters, store);
        when(store.presignedUrl(anyString())).thenAnswer(i -> "http://minio/" + i.getArgument(0));
        when(encounters.open(anyString(), anyString(), anyString())).thenAnswer(i -> "enc-" + i.getArgument(0));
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
        // hồ sơ identity giữ dữ kiện: một triệu chứng theo tổn thương (có tin nguồn) và một dị ứng dài hạn
        return new IdentityClient.ProfileDetail(id, id.substring(3), "Nguyễn Văn A", "2000-01-01", "male", "self", null,
                List.of(new IdentityClient.ProfileFact("f-allergy", "allergy", "Penicillin", "phát ban", null)));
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

    Map<String, Object> book(String user, long secondsFromNow) {
        return book(user, secondsFromNow, "doc-1");
    }

    /** Ca mẫu do migration V15 tạo (bảng clinic_shifts): 4 ca, 5 suất mỗi bác sĩ. */
    private static final List<java.time.LocalTime> SHIFT_STARTS = List.of(java.time.LocalTime.of(8, 0), java.time.LocalTime.of(10, 0),
            java.time.LocalTime.of(13, 30), java.time.LocalTime.of(15, 30));
    private static final int SHIFT_CAPACITY = 5;
    private static final java.util.concurrent.atomic.AtomicInteger NEXT_SLOT = new java.util.concurrent.atomic.AtomicInteger();

    /** Mỗi lần gọi một ca chưa dùng (từ ngày mai) để các test không tranh suất của cùng bác sĩ. */
    static Instant freshSlot() {
        int n = NEXT_SLOT.getAndIncrement();
        return java.time.LocalDate.now(ClinicalService.CLINIC_ZONE).plusDays(1 + n / SHIFT_STARTS.size()).atTime(SHIFT_STARTS.get(n % SHIFT_STARTS.size()))
                .atZone(ClinicalService.CLINIC_ZONE).toInstant();
    }

    /** `secondsFromNow` âm = giờ đã qua; dương = một ca mới chưa ai đặt. */
    Map<String, Object> book(String user, long secondsFromNow, String doctorId) {
        Instant when = secondsFromNow < 0 ? Instant.now().plusSeconds(secondsFromNow) : freshSlot();
        Map<String, Object> body = new HashMap<>(Map.of("patient_profile_id", "pp-" + user, "doctor_id", doctorId,
                "scheduled_at", when.toString(), "reason", "Nổi mảng đỏ ngứa ở khuỷu tay 3 ngày"));
        return body;
    }

    @Test
    void removedEpisodeEndpointsAreUnavailable() throws Exception {
        call(get("/api/v1/patient-profiles/pp-no-episode/episodes"), token("no-episode", "patient"), null)
                .andExpect(status().isNotFound());
        call(post("/api/v1/doctor/appointments/old/change-episode"), token("doc-1", "doctor"), Map.of("episode_id", "old"))
                .andExpect(status().isNotFound());
        mvc.perform(post("/internal/episodes/apply-turn").header("X-Internal-Key", KEY)
                .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isNotFound());
    }

    @Test
    void patientBooksAndStartsEncounterWithoutClinicalEpisode() throws Exception {
        String user = "ap-nochat";
        JsonNode booked = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600)).andExpect(status().isCreated()));
        String id = booked.get("id").asText();
        assertEquals("doc-1", booked.get("doctor_id").asText());

        String doctor = token("doc-1", "doctor");
        JsonNode detail = data(call(get("/api/v1/doctor/appointments/" + id), doctor, null).andExpect(status().isOk()));
        assertEquals(null, detail.get("intake_facts"));
        assertEquals(null, detail.get("episode"));
        // danh sách khi mọi lịch đều chưa gắn đợt
        call(get("/api/v1/appointments"), token(user, "patient"), null).andExpect(status().isOk());
        call(get("/api/v1/doctor/appointments"), doctor, null).andExpect(status().isOk());

        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isOk());
        JsonNode started = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals("in_progress", started.get("status").asText());
    }

    @Test
    void appointmentNotCheckedInByShiftEndBecomesNoShowAutomatically() throws Exception {
        java.time.LocalDate yesterday = java.time.LocalDate.now(ClinicalService.CLINIC_ZONE).minusDays(1);
        vn.derma.clinical.entity.Appointment missed = new vn.derma.clinical.entity.Appointment();
        missed.patientProfileId = "pp-ap-miss";
        missed.doctorId = "doc-1";
        missed.scheduledAt = yesterday.atTime(8, 0).atZone(ClinicalService.CLINIC_ZONE).toInstant();
        missed.createdAt = Instant.now();
        String missedId = appointments.save(missed).id;
        String upcoming = data(call(post("/api/v1/appointments"), token("ap-miss", "patient"), book("ap-miss", 3600))).get("id").asText();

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
        call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600, "ghost")).andExpect(status().isNotFound());
        Map<String, Object> noReason = book(user, 3600);
        noReason.put("reason", " ");
        call(post("/api/v1/appointments"), token(user, "patient"), noReason).andExpect(status().isUnprocessableEntity());
    }

    @Test
    void receptionChecksInOnlyConfirmedAppointmentsAndOnlyReceptionistsMayDoIt() throws Exception {
        String user = "ap-rec";
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600))).get("id").asText();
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
        Map<String, Object> first = book(user, 3600, "doc-slot");
        Instant shift = Instant.parse((String) first.get("scheduled_at"));
        String lastId = "";
        for (int i = 0; i < SHIFT_CAPACITY; i++) {
            lastId = data(call(post("/api/v1/appointments"), bearer, first).andExpect(status().isCreated())).get("id").asText();
        }
        String date = shift.atZone(ClinicalService.CLINIC_ZONE).toLocalDate().toString();
        JsonNode slots = data(call(get("/api/v1/appointments/slots").param("date", date), bearer, null).andExpect(status().isOk()));
        assertEquals(SHIFT_STARTS.size(), slots.size());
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
    void patientCanCancelAndRebook() throws Exception {
        String user = "ap-book";
        String bearer = token(user, "patient");
        call(post("/api/v1/appointments"), bearer, book(user, -60)).andExpect(status().isUnprocessableEntity());
        String id = data(call(post("/api/v1/appointments"), bearer, book(user, 3600)).andExpect(status().isCreated())).get("id").asText();
        call(get("/api/v1/appointments"), bearer, null).andExpect(jsonPath("$.data[0].status").value("confirmed"));

        call(post("/api/v1/appointments/" + id + "/cancel"), bearer, Map.of("reason", "bận")).andExpect(status().isOk()).andExpect(jsonPath("$.data.status").value("cancelled"));
        call(post("/api/v1/appointments/" + id + "/cancel"), bearer, Map.of("reason", "bận")).andExpect(status().isConflict());
        call(post("/api/v1/appointments"), bearer, book(user, 7200)).andExpect(status().isCreated());
    }

    @Test
    void strangerCannotUseSomeoneElsesProfileOrAppointment() throws Exception {
        String user = "ap-own";
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600))).get("id").asText();
        call(post("/api/v1/appointments/" + id + "/cancel"), token("stranger", "patient"), Map.of("reason", "x")).andExpect(status().isNotFound());
        call(get("/api/v1/doctor/appointments"), token(user, "patient"), null).andExpect(status().isForbidden());
    }

    @Test
    void profileUnavailableFailsLoudlyInsteadOfShowingARecordWithoutAllergies() throws Exception {
        String user = "ap-down";
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600, "doc-down"))).get("id").asText();
        org.mockito.Mockito.doThrow(vn.derma.clinical.common.AppException.badGateway("Chưa kết nối được dịch vụ hồ sơ")).when(identity).getProfiles(any());
        call(get("/api/v1/doctor/appointments"), token("doc-down", "doctor"), null).andExpect(status().isBadGateway());
        call(get("/api/v1/doctor/appointments/" + id), token("doc-down", "doctor"), null).andExpect(status().isBadGateway());
    }

    @Test
    void doctorSeesLongTermFactsAndCanRevertAndRestartSameEncounter() throws Exception {
        String user = "ap-doc";
        String id = data(call(post("/api/v1/appointments"), token(user, "patient"), book(user, 3600))).get("id").asText();
        String doctor = token("doc-1", "doctor");

        call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isConflict());
        JsonNode confirmed = data(call(get("/api/v1/doctor/appointments/" + id), doctor, null).andExpect(status().isOk()));
        assertEquals("confirmed", confirmed.get("status").asText());
        assertEquals("BS doc-1", confirmed.get("doctor_name").asText());
        // dữ kiện lâu dài đọc từ hồ sơ identity
        assertEquals("Penicillin", confirmed.get("long_term_facts").get(0).get("template_label").asText());
        assertEquals(null, confirmed.get("facts"));

        // bác sĩ khác không đụng được lịch đã có người phụ trách
        call(post("/api/v1/doctor/appointments/" + id + "/cancel"), token("doc-2", "doctor"), Map.of("reason", "x")).andExpect(status().isForbidden());

        // chưa check-in thì chưa khám được
        call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isConflict());
        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isOk());
        JsonNode started = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals("in_progress", started.get("status").asText());
        assertNotNull(started.get("encounter_id").asText());

        // Huỷ tiếp nhận rồi tiếp nhận lại dùng đúng lần khám cũ.
        call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), token("doc-2", "doctor"), null).andExpect(status().isForbidden());
        JsonNode reverted = data(call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), doctor, null).andExpect(status().isOk()));
        assertEquals("checked_in", reverted.get("status").asText());
        call(post("/api/v1/doctor/appointments/" + id + "/revert-start"), doctor, null).andExpect(status().isConflict());
        JsonNode restarted = data(call(post("/api/v1/doctor/appointments/" + id + "/start"), doctor, null).andExpect(status().isOk()));
        assertEquals(started.get("encounter_id").asText(), restarted.get("encounter_id").asText());
        verify(encounters, times(1)).open(eq(id), eq("pp-" + user), eq("doc-1"));

        call(post("/api/v1/doctor/appointments/" + id + "/cancel"), doctor, Map.of("reason", "x")).andExpect(status().isConflict());

        call(get("/api/v1/doctor/appointments"), doctor, null).andExpect(status().isOk()).andExpect(jsonPath("$.data[?(@.id=='" + id + "')].status").value("in_progress"));
        call(get("/api/v1/doctor/appointments").param("status", "confirmed").param("start", "2000-01-01T00:00:00Z"), doctor, null).andExpect(status().isOk());

        // encounter báo hoàn thành khi chốt; báo lại lần hai không lỗi
        mvc.perform(post("/internal/appointments/" + id + "/complete")).andExpect(status().isForbidden());
        mvc.perform(post("/internal/appointments/" + id + "/complete").header("X-Internal-Key", KEY)).andExpect(status().isOk());
        mvc.perform(post("/internal/appointments/" + id + "/complete").header("X-Internal-Key", KEY)).andExpect(status().isOk());
        call(get("/api/v1/appointments"), token(user, "patient"), null).andExpect(jsonPath("$.data[0].status").value("done"));
    }

    @Test
    void patientSendsImagesBeforeTheExamAndOnlyTheAssignedDoctorSeesThem() throws Exception {
        String user = "ap-img";
        String patient = token(user, "patient");
        String id = data(call(post("/api/v1/appointments"), patient, book(user, 3600))).get("id").asText();
        String url = "/api/v1/appointments/" + id + "/images";
        MockMultipartFile jpeg = new MockMultipartFile("file", "ma.jpg", "image/jpeg", new byte[] {1, 2, 3});

        call(multipart(url).file(jpeg), token("stranger", "patient"), null).andExpect(status().isNotFound());
        call(multipart(url).file(new MockMultipartFile("file", "a.pdf", "application/pdf", new byte[] {1})), patient, null).andExpect(status().isBadRequest());
        call(multipart(url).file(jpeg), patient, null).andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.url").value(org.hamcrest.Matchers.startsWith("http://minio/appointment/" + id + "/")));
        call(multipart(url).file(jpeg), patient, null).andExpect(status().isCreated());
        call(multipart(url).file(jpeg), patient, null).andExpect(status().isCreated());
        call(multipart(url).file(jpeg), patient, null).andExpect(status().isUnprocessableEntity());

        call(get("/api/v1/doctor/appointments/" + id), token("doc-1", "doctor"), null).andExpect(jsonPath("$.data.images.length()").value(3));
        call(get("/api/v1/doctor/appointments/" + id), token("doc-khac", "doctor"), null).andExpect(status().isForbidden());
        // bác sĩ đã bắt đầu khám thì bệnh nhân không gửi thêm
        call(post("/api/v1/reception/appointments/" + id + "/check-in"), token("rec-1", "receptionist"), null).andExpect(status().isOk());
        call(post("/api/v1/doctor/appointments/" + id + "/start"), token("doc-1", "doctor"), null).andExpect(status().isOk());
        call(multipart(url).file(jpeg), patient, null).andExpect(status().isConflict());
    }
}
