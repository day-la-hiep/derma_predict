package vn.derma.conversation.service;

public class ConversationEvents {

    private final StringRedisTemplate redis;
    private final ObjectMapper json;

    public void publish(String conversationId, Map<String, Object> event) {
        // ghi sự kiện vào Redis stream
    }
}