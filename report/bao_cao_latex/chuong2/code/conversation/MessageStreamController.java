package vn.derma.conversation.controller;

public class MessageStreamController {

    private final ConversationService conversations;
    private final DermaProperties properties;
    private final ObjectMapper json;

    @GetMapping("/conversations/{conversationId}/stream")
    SseEmitter stream(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId, @RequestHeader(name = "Last-Event-ID", required = false) String lastEventId) {
        // mở SSE stream sự kiện của hội thoại
    }

    private void pump(SseEmitter emitter, AtomicBoolean open, String key, String startId) {
        // đọc Redis stream và đẩy sự kiện ra SSE
    }
}

