package vn.derma.conversation;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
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
import vn.derma.conversation.client.AiClient;
import vn.derma.conversation.client.IdentityClient;
import vn.derma.conversation.service.AttachmentStore;
import vn.derma.conversation.service.ConversationEvents;

@SpringBootTest
@AutoConfigureMockMvc
class ConversationApiTest {

    private static final String SECRET = "derma-secret-key-change-in-production-datn-2026";
    private static final String INTERNAL_KEY = "derma-internal-key-change-in-production";
    /** Access token do `core/app/config/security.py` (PyJWT) ký, hạn tới 2100: conversation phải đọc được token Python. */
    private static final String PYTHON_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyLTkiLCJ1c2VybmFtZSI6ImJzLmFuIiwicm9sZSI6ImRvY3RvciIsInR5cGUiOiJhY2Nlc3MiLCJpYXQiOjE3OTQyMzcwODAsImV4cCI6NDk0NzgzNzA4MH0.vqR2ZlXy0VsDTdpldPOwiUqZMx-A68jtKigejiC-H4Q";

    @Autowired
    MockMvc mvc;
    @Autowired
    ObjectMapper json;
    @MockitoBean
    StringRedisTemplate redis;
    @MockitoBean
    ConversationEvents events;
    @MockitoBean
    AiClient ai;
    @MockitoBean
    IdentityClient identity;
    @MockitoBean
    AttachmentStore store;

    @BeforeEach
    @SuppressWarnings("unchecked")
    void setUpFakes() {
        reset(ai, events, identity, store);
        when(identity.getUser(anyString())).thenAnswer(i -> Optional.of(new IdentityClient.UserRef(i.getArgument(0), "BS. " + i.getArgument(0), "doctor")));
        when(identity.getProfiles(any())).thenAnswer(i -> {
            Map<String, IdentityClient.ProfileDetail> out = new java.util.HashMap<>();
            // hồ sơ `pp-<user>` thuộc tài khoản `<user>` (khớp resolveProfile bên dưới)
            ((java.util.Collection<String>) i.getArgument(0)).forEach(id -> out.put(id, new IdentityClient.ProfileDetail(id, id.startsWith("pp-") ? id.substring(3) : "u", "Bệnh nhân " + id, "1990-01-01", "male", "self", null)));
            return out;
        });
        when(store.presignedUrl(anyString())).thenAnswer(i -> "http://minio/" + i.getArgument(0));
    }

    String token(String userId) throws Exception {
        return token(userId, "patient");
    }

    String token(String userId, String role) throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder().subject(userId).claim("role", role).claim("type", "access")
                .expirationTime(Date.from(Instant.now().plusSeconds(600))).build();
        SignedJWT jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), claims);
        jwt.sign(new MACSigner(SECRET.getBytes(StandardCharsets.UTF_8)));
        return jwt.serialize();
    }

    ResultActions call(MockHttpServletRequestBuilder request, String bearer, Object body) throws Exception {
        if (bearer != null) {
            request.header("Authorization", "Bearer " + bearer);
        }
        if (body != null) {
            request.contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body));
        }
        return mvc.perform(request);
    }

    ResultActions internal(MockHttpServletRequestBuilder request, Object body) throws Exception {
        request.header("X-Internal-Key", INTERNAL_KEY);
        if (body != null) {
            request.contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body));
        }
        return mvc.perform(request);
    }

    JsonNode data(ResultActions result) throws Exception {
        return json.readTree(result.andReturn().getResponse().getContentAsString()).get("data");
    }

    /** Tạo hội thoại có lượt đầu; trả (conversationId, id tin AI đang chờ). */
    String[] createConversation(String user, String content) throws Exception {
        reset(ai);
        String conversationId = data(call(post("/api/v1/conversations"), token(user), Map.of("content", content)).andExpect(status().isCreated())).get("id").asText();
        ArgumentCaptor<AiClient.TurnRequest> sent = ArgumentCaptor.forClass(AiClient.TurnRequest.class);
        verify(ai).startTurn(sent.capture());
        return new String[] {conversationId, sent.getValue().messageId()};
    }

    void finishTurn(String assistantId) throws Exception {
        internal(post("/internal/turns/" + assistantId + "/result"), Map.of("status", "done", "content", "Đây là câu trả lời.", "reasoning", List.of(Map.of("tool", "x"))))
                .andExpect(status().isOk());
    }

    @Test
    void readsAccessTokenIssuedByPython() throws Exception {
        call(get("/api/v1/conversations"), PYTHON_TOKEN, null).andExpect(status().isOk()).andExpect(jsonPath("$.data").isArray());
    }

    @Test
    void createConversationStartsFirstTurnOnAiWithOnlyIds() throws Exception {
        String[] ids = createConversation("u-create", "Da tôi bị ngứa");
        ArgumentCaptor<AiClient.TurnRequest> sent = ArgumentCaptor.forClass(AiClient.TurnRequest.class);
        verify(ai).startTurn(sent.capture());
        AiClient.TurnRequest request = sent.getValue();
        assertEquals(List.of("turn", ids[0], "Da tôi bị ngứa"), List.of(request.type(), request.conversationId(), request.content()));
        assertTrue(request.userMessageId() != null && request.messageId() != null);

        JsonNode messages = data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-create"), null).andExpect(status().isOk()));
        assertEquals(2, messages.size());
        assertEquals("patient", messages.get(0).get("sender").asText());
        assertEquals("queued", messages.get(1).get("status").asText());
        call(get("/api/v1/conversations"), token("u-create"), null).andExpect(jsonPath("$.data[0].patient_profile_id").doesNotExist())
                .andExpect(jsonPath("$.data[0].model").value("gemini-3.5-flash"));
    }

    @Test
    void validatesModel() throws Exception {
        call(post("/api/v1/conversations"), token("u-val"), Map.of("content", "x", "model", "khong-co")).andExpect(status().isUnprocessableEntity());
        call(get("/api/v1/conversations"), null, null).andExpect(status().isUnauthorized());
        call(get("/api/v1/models"), null, null).andExpect(status().isOk()).andExpect(jsonPath("$.data[0].id").value("gemini-3.5-flash"));
    }

    @Test
    void sendMessageIsRejectedWhileTurnIsActiveThenAcceptedAfterResult() throws Exception {
        String[] ids = createConversation("u-send", "Xin chào");
        String body = "{\"client_message_id\":\"c1\",\"content\":\"hỏi thêm\"}";
        mvc.perform(post("/api/v1/conversations/" + ids[0] + "/messages").header("Authorization", "Bearer " + token("u-send")).contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isConflict());

        finishTurn(ids[1]);
        reset(ai);
        ResultActions accepted = mvc.perform(post("/api/v1/conversations/" + ids[0] + "/messages").header("Authorization", "Bearer " + token("u-send")).contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.data.assistant_message.status").value("queued"));
        String corr = data(accepted).get("user_message").get("id").asText();
        ArgumentCaptor<AiClient.TurnRequest> sent = ArgumentCaptor.forClass(AiClient.TurnRequest.class);
        verify(ai).startTurn(sent.capture());
        assertEquals(List.of("hỏi thêm", "c1", corr), List.of(sent.getValue().content(), sent.getValue().corrId(), sent.getValue().userMessageId()));
        call(post("/api/v1/conversations/" + ids[0] + "/messages"), token("u-send"), Map.of("client_message_id", "c2", "content", "x", "attached_files", List.of(Map.of("storage_key", "k"))))
                .andExpect(status().isBadRequest());
    }

    @Test
    void turnResultReplacesContentStatusAndMetadata() throws Exception {
        String[] ids = createConversation("u-result", "Xin chào");
        finishTurn(ids[1]);
        JsonNode assistant = data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-result"), null)).get(1);
        assertEquals("done", assistant.get("status").asText());
        assertEquals("Đây là câu trả lời.", assistant.get("content").asText());
        assertEquals("x", assistant.get("metadata").get("reasoning").get(0).get("tool").asText());
        assertEquals("text", assistant.get("metadata").get("message_type").asText());
        internal(post("/internal/turns/khong-co/result"), Map.of("status", "done")).andExpect(status().isNotFound());
        mvc.perform(post("/internal/turns/" + ids[1] + "/result").contentType(MediaType.APPLICATION_JSON).content("{\"status\":\"done\"}")).andExpect(status().isForbidden());
    }

    @Test
    void cancelClosesTheMessageOnlyWhenAiDoesNotHoldTheTurn() throws Exception {
        String[] ids = createConversation("u-cancel", "Xin chào");
        when(ai.cancelTurn(ids[1])).thenReturn(true);
        call(post("/api/v1/conversations/" + ids[0] + "/cancel"), token("u-cancel"), null).andExpect(status().isAccepted());
        verify(events, never()).publish(eq(ids[0]), eq(Map.of("type", "message.done", "conversation_id", ids[0], "message_id", ids[1], "content", "")));
        assertEquals("queued", data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-cancel"), null)).get(1).get("status").asText());

        when(ai.cancelTurn(ids[1])).thenReturn(false);
        call(post("/api/v1/conversations/" + ids[0] + "/cancel"), token("u-cancel"), null).andExpect(status().isAccepted());
        assertEquals("done", data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-cancel"), null)).get(1).get("status").asText());
        verify(events).publish(eq(ids[0]), eq(Map.of("type", "message.done", "conversation_id", ids[0], "message_id", ids[1], "content", "")));
    }

    @Test
    void aiFailureClosesTheAssistantMessageWithAnErrorText() throws Exception {
        doThrow(new IllegalStateException("ai chết")).when(ai).startTurn(any());
        String conversationId = data(call(post("/api/v1/conversations"), token("u-fail"), Map.of("content", "Xin chào")).andExpect(status().isCreated())).get("id").asText();
        JsonNode assistant = data(call(get("/api/v1/conversations/" + conversationId + "/messages"), token("u-fail"), null)).get(1);
        assertEquals("done", assistant.get("status").asText());
        assertTrue(assistant.get("content").asText().startsWith("Xin lỗi, hệ thống gặp sự cố"));
    }

    @Test
    void conversationsAreOnlyVisibleToTheirOwner() throws Exception {
        String[] ids = createConversation("u-owner", "Xin chào");
        call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-other"), null).andExpect(status().isNotFound());
        call(patch("/api/v1/conversations/" + ids[0] + "/model"), token("u-other"), Map.of("model", "gemma4-26b")).andExpect(status().isNotFound());
        call(get("/api/v1/conversations"), token("u-other"), null).andExpect(jsonPath("$.data.length()").value(0));
        call(patch("/api/v1/conversations/" + ids[0] + "/model"), token("u-owner"), Map.of("model", "deepseek-v4-pro")).andExpect(jsonPath("$.data.model").value("deepseek-v4-pro"));
    }

    @Test
    void internalEndpointsServeAiAndIdentity() throws Exception {
        String[] ids = createConversation("u-int", "Da tôi ngứa");
        finishTurn(ids[1]);
        JsonNode info = data(internal(get("/internal/conversations/" + ids[0]), null));
        // ai chỉ nhận cấu hình model, không có gì về người dùng / hồ sơ
        assertEquals(List.of("image_model", "model"), sortedFieldNames(info));
        JsonNode history = data(internal(get("/internal/conversations/" + ids[0] + "/history"), null));
        assertEquals(List.of("patient", "Da tôi ngứa", "text"), List.of(history.get(0).get("sender").asText(), history.get(0).get("content").asText(), history.get(0).get("message_type").asText()));
        assertEquals("ai", history.get(1).get("sender").asText());
        // Chat AI không gắn hồ sơ nên không chặn xoá hồ sơ.
        assertEquals(false, data(internal(get("/internal/patients/pp-u-int/has-data"), null)).get("has_data").asBoolean());
        internal(get("/internal/conversations/khong-co"), null).andExpect(status().isNotFound());
    }

    @Test
    void uploadAcceptsOnlySmallImagesAndReturnsFileDtoWithoutEnvelope() throws Exception {
        String bearer = token("u-up");
        ResultActions ok = mvc.perform(multipart("/api/v1/uploads").file(new MockMultipartFile("file", "da-tay.png", "image/png", new byte[] {1, 2, 3})).header("Authorization", "Bearer " + bearer))
                .andExpect(status().isOk()).andExpect(jsonPath("$.file_name").value("da-tay.png")).andExpect(jsonPath("$.content_type").value("image/png"))
                .andExpect(jsonPath("$.size").value(3)).andExpect(jsonPath("$.storage_key").value(org.hamcrest.Matchers.endsWith(".png")));
        String key = json.readTree(ok.andReturn().getResponse().getContentAsString()).get("storage_key").asText();
        verify(store).put(eq(key), eq(new byte[] {1, 2, 3}), eq("image/png"));
        assertEquals("http://minio/" + key, json.readTree(ok.andReturn().getResponse().getContentAsString()).get("url").asText());
        mvc.perform(multipart("/api/v1/uploads").file(new MockMultipartFile("file", "a.pdf", "application/pdf", new byte[] {1})).header("Authorization", "Bearer " + bearer))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").value("Định dạng không hỗ trợ: application/pdf"));
        mvc.perform(multipart("/api/v1/uploads").file(new MockMultipartFile("file", "a.png", "image/png", new byte[10 * 1024 * 1024 + 1])).header("Authorization", "Bearer " + bearer))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").value("File vượt quá 10MB."));
        mvc.perform(multipart("/api/v1/uploads").file(new MockMultipartFile("file", "a.png", "image/png", new byte[] {1}))).andExpect(status().isUnauthorized());
    }

    @Test
    void messageWithImageIsLinkedToTheFileAndForwardedToAi() throws Exception {
        String bearer = token("u-img");
        String[] ids = createConversation("u-img", "Xin chào");
        finishTurn(ids[1]);
        String key = json.readTree(mvc.perform(multipart("/api/v1/uploads").file(new MockMultipartFile("file", "ton-thuong.jpg", "image/jpeg", new byte[] {9}))
                .header("Authorization", "Bearer " + bearer)).andReturn().getResponse().getContentAsString()).get("storage_key").asText();

        reset(ai);
        ResultActions sent = call(post("/api/v1/conversations/" + ids[0] + "/messages"), bearer,
                Map.of("client_message_id", "c1", "content", "ảnh vùng da", "attached_files", List.of(Map.of("storage_key", key))))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.data.user_message.metadata.message_type").value("attached"))
                .andExpect(jsonPath("$.data.user_message.metadata.attached_files[0].file_name").value("ton-thuong.jpg"))
                .andExpect(jsonPath("$.data.user_message.metadata.attached_files[0].url").value("http://minio/" + key));
        assertTrue(data(sent).get("assistant_message") != null);
        ArgumentCaptor<AiClient.TurnRequest> turn = ArgumentCaptor.forClass(AiClient.TurnRequest.class);
        verify(ai).startTurn(turn.capture());
        assertEquals(List.of(new AiClient.AttachmentRef("ton-thuong.jpg", "image/jpeg", key)), turn.getValue().attachedFiles());

        JsonNode listed = data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), bearer, null));
        assertEquals(key, listed.get(2).get("metadata").get("attached_files").get(0).get("storage_key").asText());
        assertTrue(listed.get(0).get("metadata").get("attached_files") == null);

        finishTurn(turn.getValue().messageId());
        call(post("/api/v1/conversations/" + ids[0] + "/messages"), bearer,
                Map.of("client_message_id", "c2", "content", "x", "attached_files", List.of(Map.of("storage_key", "chua-upload.png"))))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.detail").value("Tệp đính kèm chưa được tải lên: chua-upload.png"));
    }

    List<String> sortedFieldNames(JsonNode node) {
        List<String> names = new java.util.ArrayList<>(node.propertyNames());
        java.util.Collections.sort(names);
        return names;
    }

    @Autowired
    vn.derma.conversation.repository.ConversationRepository conversations;

    @Test
    void historicalFollowupCannotBeReadOrReusedAsAiChat() throws Exception {
        var channel = new vn.derma.conversation.entity.Conversation();
        channel.userId = "u-archived";
        channel.patientProfileId = "pp-archived";
        channel.doctorId = "d-archived";
        channel.encounterId = "enc-archived";
        channel.kind = "doctor_followup";
        channel.model = "gemini-3.5-flash";
        conversations.save(channel);
        assertTrue(data(internal(get("/internal/patients/pp-archived/has-data"), null)).get("has_data").asBoolean());
        String patient = token(channel.userId);
        call(get("/api/v1/conversations"), patient, null).andExpect(jsonPath("$.data.length()").value(0));
        for (String access : List.of(patient, token(channel.doctorId, "doctor"))) {
            call(get("/api/v1/conversations/" + channel.id + "/messages"), access, null).andExpect(status().isNotFound());
            call(get("/api/v1/conversations/" + channel.id + "/stream"), access, null).andExpect(status().isNotFound());
            call(post("/api/v1/conversations/" + channel.id + "/messages"), access,
                    Map.of("client_message_id", "archived", "content", "Không gửi vào kênh cũ"))
                    .andExpect(status().isNotFound());
        }
        call(post("/api/v1/conversations/" + channel.id + "/cancel"), patient, null).andExpect(status().isNotFound());
        call(patch("/api/v1/conversations/" + channel.id + "/model"), patient, Map.of("model", channel.model)).andExpect(status().isNotFound());
        verify(ai, never()).startTurn(any());
    }

    @Autowired
    vn.derma.conversation.service.MessageService messageService;

    @Test
    void staleQueuedAiTurnsAreClosedWithAnErrorTextSoTheUserCanSendAgain() throws Exception {
        String[] ids = createConversation("u-stale", "Xin chào");
        assertEquals(0, messageService.closeStaleTurns(Instant.now().minusSeconds(3600)));
        assertTrue(messageService.closeStaleTurns(Instant.now().plusSeconds(60)) >= 1);
        JsonNode assistant = data(call(get("/api/v1/conversations/" + ids[0] + "/messages"), token("u-stale"), null)).get(1);
        assertEquals("done", assistant.get("status").asText());
        assertTrue(assistant.get("content").asText().startsWith("Xin lỗi, hệ thống gặp sự cố"));
        verify(events).publish(eq(ids[0]), eq(Map.of("type", "message.done", "conversation_id", ids[0], "message_id", ids[1], "content", assistant.get("content").asText())));
        call(post("/api/v1/conversations/" + ids[0] + "/messages"), token("u-stale"), Map.of("client_message_id", "c", "content", "x")).andExpect(status().isAccepted());
    }


}
