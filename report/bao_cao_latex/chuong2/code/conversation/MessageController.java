package vn.derma.conversation.controller;

public class MessageController {

    private final ConversationService conversations;
    private final MessageService messages;

    @GetMapping("/api/v1/conversations/{conversationId}/messages")
    ApiResponse<List<MessageOutput>> listMessages(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId) {
        // liệt kê tin nhắn trong hội thoại
    }

    @PostMapping("/api/v1/conversations/{conversationId}/messages")
    @ResponseStatus(HttpStatus.ACCEPTED)
    ApiResponse<SendMessageResult> sendMessage(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId, @Valid @RequestBody SendMessageInput body) {
        // gửi tin nhắn người dùng và mở lượt trả lời
    }

    @PostMapping("/api/v1/conversations/{conversationId}/cancel")
    @ResponseStatus(HttpStatus.ACCEPTED)
    ApiResponse<Void> cancel(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId) {
        // huỷ lượt trả lời đang chạy
    }

    @PostMapping("/internal/turns/{messageId}/result")
    ApiResponse<Void> postTurnResult(@PathVariable String messageId, @Valid @RequestBody TurnResultInput body) {
        // nhận kết quả lượt chat từ ai_service
    }
}


