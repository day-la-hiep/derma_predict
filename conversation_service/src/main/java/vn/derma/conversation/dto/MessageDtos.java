package vn.derma.conversation.dto;

import java.util.List;
import java.util.Map;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

public final class MessageDtos {

    private MessageDtos() {
    }

    /** Tệp trên wire; `url` là link tạm sinh lại mỗi lần trả tin (link hết hạn nên không lưu). */
    public record FileDto(String fileName, String storageKey, String contentType, Long size, String createdAt, String url) {
    }

    public record AttachedFile(@NotBlank String storageKey) {
    }

    public record SendMessageInput(@NotBlank String clientMessageId, @NotNull String content, String modelId, String imageModelId, List<AttachedFile> attachedFiles) {
    }

    /** `metadata` gộp `message_type`, `attached_files`, `video_call` và phần AI lưu (`reasoning`) như `MessageMetadataDto` của core. */
    public record MessageOutput(String id, String conversationId, String role, String content, String status,
            Map<String, Object> metadata, String createdAt) {
    }

    public record SendMessageResult(MessageOutput userMessage, MessageOutput assistantMessage) {
    }

    /** Kết quả cuối của lượt do ai gửi về (`POST /internal/turns/{messageId}/result`). */
    public record TurnResultInput(@NotBlank String status, String content, List<Map<String, Object>> reasoning) {
    }


    /** Gợi ý bệnh do ai tính xong: ghi thành một cặp tin đã hoàn tất, không mở lượt agent. */
    public record SuggestionInput(@NotBlank String userId, @NotBlank String userContent, List<AttachedFile> attachedFiles,
            @NotBlank String aiContent) {
    }

    public record ConversationInfo(String model, String imageModel) {
    }
}
