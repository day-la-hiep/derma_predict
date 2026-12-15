package vn.derma.conversation.controller;

import lombok.AllArgsConstructor;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.conversation.common.ApiResponse;
import vn.derma.conversation.common.AuthenticatedUser;
import vn.derma.conversation.common.CurrentUser;
import vn.derma.conversation.dto.MessageDtos.MessageOutput;
import vn.derma.conversation.dto.MessageDtos.SendMessageInput;
import vn.derma.conversation.dto.MessageDtos.SendMessageResult;
import vn.derma.conversation.dto.MessageDtos.SuggestionInput;
import vn.derma.conversation.dto.MessageDtos.TurnResultInput;
import vn.derma.conversation.service.ConversationService;
import vn.derma.conversation.service.MessageService;

/** Entity chính: Message. `/internal/**` chỉ cho service khác gọi (interceptor kiểm `X-Internal-Key`). */
@RestController
@AllArgsConstructor
public class MessageController {

    private final ConversationService conversations;
    private final MessageService messages;

    @GetMapping("/api/v1/conversations/{conversationId}/messages")
    ApiResponse<List<MessageOutput>> listMessages(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId) {
        conversations.requireAccess(conversationId, user.id());
        return new ApiResponse<>(messages.listForRoom(conversationId));
    }

    @PostMapping("/api/v1/conversations/{conversationId}/messages")
    @ResponseStatus(HttpStatus.ACCEPTED)
    ApiResponse<SendMessageResult> sendMessage(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId,
            @Valid @RequestBody SendMessageInput body) {
        return new ApiResponse<>(messages.send(conversationId, user, body));
    }

    /** Huỷ lượt AI đang chạy của hội thoại. */
    @PostMapping("/api/v1/conversations/{conversationId}/cancel")
    @ResponseStatus(HttpStatus.ACCEPTED)
    ApiResponse<Void> cancel(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId) {
        messages.cancel(conversationId, user.id());
        return new ApiResponse<>(null);
    }

    /** ai ghi kết quả gợi ý bệnh của bệnh nhân vào hội thoại. */
    @PostMapping("/internal/conversations/{conversationId}/suggestions")
    ApiResponse<SendMessageResult> postSuggestion(@PathVariable String conversationId, @Valid @RequestBody SuggestionInput body) {
        return new ApiResponse<>(messages.addSuggestion(conversationId, body));
    }

    /** ai trả kết quả lượt chat; chỉ conversation ghi tin nhắn xuống DB. */
    @PostMapping("/internal/turns/{messageId}/result")
    ApiResponse<Void> postTurnResult(@PathVariable String messageId, @Valid @RequestBody TurnResultInput body) {
        messages.applyTurnResult(messageId, body);
        return new ApiResponse<>(null);
    }
}
