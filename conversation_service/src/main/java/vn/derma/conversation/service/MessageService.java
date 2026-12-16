package vn.derma.conversation.service;

import lombok.AllArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import vn.derma.conversation.client.AiClient;
import vn.derma.conversation.common.AppException;
import vn.derma.conversation.common.AuthenticatedUser;
import vn.derma.conversation.config.DermaProperties;
import vn.derma.conversation.dto.MessageDtos.AttachedFile;
import vn.derma.conversation.dto.MessageDtos.FileDto;
import vn.derma.conversation.dto.MessageDtos.MessageOutput;
import vn.derma.conversation.dto.MessageDtos.SendMessageInput;
import vn.derma.conversation.dto.MessageDtos.SendMessageResult;
import vn.derma.conversation.dto.MessageDtos.SuggestionInput;
import vn.derma.conversation.dto.MessageDtos.TurnResultInput;
import vn.derma.conversation.mapper.ConversationMapper;
import vn.derma.conversation.entity.Conversation;
import vn.derma.conversation.entity.Message;
import vn.derma.conversation.entity.MessageFile;
import vn.derma.conversation.entity.StoredFile;
import vn.derma.conversation.repository.ConversationRepository;
import vn.derma.conversation.repository.MessageFileRepository;
import vn.derma.conversation.repository.MessageRepository;
import vn.derma.conversation.repository.StoredFileRepository;

@Service
@Slf4j
@AllArgsConstructor
public class MessageService {

    private record Turn(Message user, Message assistant, List<StoredFile> files) {
    }

    /** Lượt AI đang chạy. */
    private static final Set<String> ACTIVE_TURN = Set.of("queued", "streaming");
    private static final String ERROR_TEXT = "Xin lỗi, hệ thống gặp sự cố khi xử lý câu hỏi này (có thể do quá tải tạm thời). Vui lòng thử lại sau ít phút.";
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {
    };

    private final MessageRepository messages;
    private final ConversationRepository conversations;
    private final AiClient ai;
    private final ConversationEvents events;
    private final ObjectMapper json;
    private final TransactionTemplate tx;
    private final DermaProperties properties;
    private final StoredFileRepository files;
    private final MessageFileRepository links;
    private final AttachmentStore store;
    private final ConversationMapper mapper;

    /** Quyền xem đã kiểm ở controller. */
    public List<MessageOutput> listForRoom(String conversationId) {
        List<Message> all = messages.findByConversationIdOrderByCreatedAtAsc(conversationId);
        Map<String, List<StoredFile>> attached = attachedFilesOf(all);
        return all.stream().map(m -> toOutput(m, attached.get(m.id))).toList();
    }

    public SendMessageResult send(String conversationId, AuthenticatedUser user, SendMessageInput input) {
        Conversation conversation = conversations.findById(conversationId).orElseThrow(() -> AppException.notFound("hội thoại"));
        if (!conversation.userId.equals(user.id())) {
            throw AppException.notFound("hội thoại");
        }
        List<StoredFile> attachments = resolveAttachments(input.attachedFiles());
        if (messages.existsByConversationIdAndRoleAndStatusIn(conversationId, "ai", ACTIVE_TURN)) {
            throw AppException.conflict("Trợ lý đang trả lời hoặc đang chờ bạn trả lời câu hỏi, vui lòng đợi.");
        }
        if (input.modelId() != null && properties.models().contains(input.modelId()) && !input.modelId().equals(conversation.model)) {
            conversation.model = input.modelId();
            conversations.save(conversation);
        }
        if (input.imageModelId() != null && properties.imageModels().contains(input.imageModelId()) && !input.imageModelId().equals(conversation.imageModel)) {
            conversation.imageModel = input.imageModelId();
            conversations.save(conversation);
        }
        Turn turn = openTurn(conversationId, input.content(), attachments);
        announce(turn.user(), attachments);
        dispatch(new AiClient.TurnRequest("turn", conversationId, turn.assistant().id, turn.user().id, input.clientMessageId(), input.content(),
                imagesForAi(attachments), user.role()));
        return new SendMessageResult(toOutput(turn.user(), attachments), toOutput(messages.findById(turn.assistant().id).orElse(turn.assistant())));
    }

    public SendMessageResult addSuggestion(String conversationId, SuggestionInput input) {
        getOwned(conversationId, input.userId());
        if (messages.existsByConversationIdAndRoleAndStatusIn(conversationId, "ai", ACTIVE_TURN)) {
            throw AppException.conflict("Trợ lý đang trả lời hoặc đang chờ bạn trả lời câu hỏi, vui lòng đợi.");
        }
        List<StoredFile> attachments = resolveAttachments(input.attachedFiles());
        Turn turn = tx.execute(status -> {
            Message user = saveUserMessage(conversationId, "patient", input.userContent(), attachments).user();
            Message answer = new Message();
            answer.conversationId = conversationId;
            answer.role = "ai";
            answer.status = "done";
            answer.content = input.aiContent();
            // FE dựa vào đây để hiện nút đặt lịch kèm mô tả điền sẵn
            answer.metadata = json.writeValueAsString(Map.of("booking_description", input.userContent()));
            return new Turn(user, messages.save(answer), attachments);
        });
        return new SendMessageResult(toOutput(turn.user(), attachments), toOutput(turn.assistant()));
    }

    /** Lượt đầu của hội thoại vừa tạo (có nội dung). */
    public void startFirstTurn(Conversation conversation, String content) {
        Turn turn = openTurn(conversation.id, content, List.of());
        announce(turn.user(), List.of());
        dispatch(new AiClient.TurnRequest("turn", conversation.id, turn.assistant().id, turn.user().id, null, content, null, null));
    }

    public void cancel(String conversationId, String userId) {
        getOwned(conversationId, userId);
        Optional<Message> active = messages.findFirstByConversationIdAndRoleAndStatusInOrderByCreatedAtDesc(conversationId, "ai", ACTIVE_TURN);
        if (active.isEmpty()) {
            return;
        }
        boolean cancelled;
        try {
            cancelled = ai.cancelTurn(active.get().id);
        } catch (RuntimeException e) {
            log.warn("Không gọi được ai để dừng lượt {}; tự đóng tin nhắn", active.get().id, e);
            cancelled = false;
        }
        // ai không giữ lượt này (chưa chạy, hoặc ai đã khởi động lại): tự đóng để người dùng không bị kẹt
        if (!cancelled) {
            closeWithText(active.get(), "");
        }
    }

    /** ai gửi kết quả cuối của lượt: thay toàn bộ `metadata` (reasoning) bằng bản mới nhất. */
    public void applyTurnResult(String messageId, TurnResultInput input) {
        Message message = messages.findById(messageId).orElseThrow(() -> AppException.notFound("tin nhắn " + messageId));
        Map<String, Object> metadata = new HashMap<>();
        if (input.reasoning() != null && !input.reasoning().isEmpty()) {
            metadata.put("reasoning", input.reasoning());
        }
        message.content = input.content() == null ? "" : input.content();
        message.status = input.status();
        message.metadata = metadata.isEmpty() ? null : json.writeValueAsString(metadata);
        messages.save(message);
    }

    /** Lượt AI treo quá hạn (ai chết giữa chừng, không gửi kết quả về): đóng bằng câu báo lỗi để người dùng gửi được tin mới. Trả số tin đã đóng. */
    public int closeStaleTurns(java.time.Instant cutoff) {
        List<Message> stale = messages.findByRoleAndStatusInAndCreatedAtBefore("ai", Set.of("queued", "streaming"), cutoff);
        stale.forEach(m -> closeWithText(m, ERROR_TEXT));
        return stale.size();
    }

    public MessageOutput toOutput(Message m) {
        return toOutput(m, List.of());
    }

    public MessageOutput toOutput(Message m, List<StoredFile> attachedFiles) {
        Map<String, Object> metadata = new HashMap<>(readMetadata(m));
        metadata.put("message_type", m.messageType);
        if (attachedFiles != null && !attachedFiles.isEmpty()) {
            metadata.put("attached_files", attachedFiles.stream().map(this::toFileDto).toList());
        }
        return mapper.toMessageOutput(m, metadata);
    }

    private Conversation getOwned(String conversationId, String userId) {
        return conversations.findByIdAndUserId(conversationId, userId).orElseThrow(() -> AppException.notFound("hội thoại"));
    }

    private Turn saveUserMessage(String conversationId, String role, String content, List<StoredFile> attachments) {
        Message m = new Message();
        m.conversationId = conversationId;
        m.role = role;
        m.messageType = attachments.isEmpty() ? "text" : "attached";
        m.content = content;
        m.status = "done";
        Message saved = messages.save(m);
        attachments.forEach(f -> {
            MessageFile link = new MessageFile();
            link.messageId = saved.id;
            link.fileId = f.id;
            links.save(link);
        });
        return new Turn(saved, null, attachments);
    }

    public FileDto toFileDto(StoredFile f) {
        return mapper.toFileDto(f, store.presignedUrl(f.storageKey));
    }

    private List<StoredFile> resolveAttachments(List<AttachedFile> requested) {
        if (requested == null || requested.isEmpty()) {
            return List.of();
        }
        List<String> keys = requested.stream().map(AttachedFile::storageKey).toList();
        Map<String, StoredFile> found = new LinkedHashMap<>();
        files.findByStorageKeyIn(keys).forEach(f -> found.put(f.storageKey, f));
        List<String> missing = keys.stream().filter(k -> !found.containsKey(k)).toList();
        if (!missing.isEmpty()) {
            throw AppException.badRequest("Tệp đính kèm chưa được tải lên: " + String.join(", ", missing));
        }
        return keys.stream().map(found::get).toList();
    }

    private Map<String, List<StoredFile>> attachedFilesOf(List<Message> all) {
        if (all.isEmpty()) {
            return Map.of();
        }
        Map<String, StoredFile> byId = new HashMap<>();
        List<MessageFile> relations = links.findByMessageIdIn(all.stream().map(m -> m.id).toList());
        files.findAllById(relations.stream().map(r -> r.fileId).distinct().toList()).forEach(f -> byId.put(f.id, f));
        Map<String, List<StoredFile>> out = new HashMap<>();
        relations.forEach(r -> out.computeIfAbsent(r.messageId, k -> new java.util.ArrayList<>()).add(byId.get(r.fileId)));
        return out;
    }

    /** Chỉ chuyển ảnh sang ai (phân loại da); tệp khác ai không dùng. */
    private List<AiClient.AttachmentRef> imagesForAi(List<StoredFile> attachments) {
        List<AiClient.AttachmentRef> images = attachments.stream().filter(f -> f.contentType != null && f.contentType.startsWith("image/"))
                .map(f -> new AiClient.AttachmentRef(f.fileName, f.contentType, f.storageKey)).toList();
        return images.isEmpty() ? null : images;
    }

    private Turn openTurn(String conversationId, String content, List<StoredFile> attachments) {
        return tx.execute(status -> {
            Message user = saveUserMessage(conversationId, "patient", content, attachments).user();
            Message assistant = new Message();
            assistant.conversationId = conversationId;
            assistant.role = "ai";
            assistant.status = "queued";
            assistant.metadata = "{\"reasoning\":[]}";
            return new Turn(user, messages.save(assistant), attachments);
        });
    }

    /** Gửi lượt sang ai sau khi DB đã commit; ai không nhận được thì đóng tin nhắn bằng thông báo lỗi để FE không chờ mãi. */
    private void dispatch(AiClient.TurnRequest request) {
        try {
            ai.startTurn(request);
        } catch (RuntimeException e) {
            log.error("Không gửi được lượt {} sang ai", request.messageId(), e);
            messages.findById(request.messageId()).ifPresent(m -> closeWithText(m, ERROR_TEXT));
        }
    }

    private void closeWithText(Message message, String content) {
        message.content = content;
        message.status = "done";
        messages.save(message);
        events.publish(message.conversationId, Map.of("type", "message.done", "conversation_id", message.conversationId,
                "message_id", message.id, "content", content));
    }

    private void announce(Message message, List<StoredFile> attachments) {
        events.publish(message.conversationId, Map.of("type", "message.created", "message", toOutput(message, attachments)));
    }

    private Map<String, Object> readMetadata(Message m) {
        return m.metadata == null || m.metadata.isBlank() ? Map.of() : json.readValue(m.metadata, MAP_TYPE);
    }
}
