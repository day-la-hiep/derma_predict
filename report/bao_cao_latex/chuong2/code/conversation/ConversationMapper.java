package vn.derma.conversation.mapper;

public interface ConversationMapper {

    // map hội thoại sang DTO
    ConversationOutput toConversationOutput(Conversation conversation);

    @Mapping(target = "id", source = "message.id")
    @Mapping(target = "conversationId", source = "message.conversationId")
    @Mapping(target = "role", source = "message.role")
    @Mapping(target = "content", source = "message.content")
    @Mapping(target = "status", source = "message.status")
    @Mapping(target = "createdAt", source = "message.createdAt")
    @Mapping(target = "metadata", source = "metadata")
    // map tin nhắn kèm metadata sang DTO
    MessageOutput toMessageOutput(Message message, Map<String, Object> metadata);

    @Mapping(target = "fileName", source = "file.fileName")
    @Mapping(target = "storageKey", source = "file.storageKey")
    @Mapping(target = "contentType", source = "file.contentType")
    @Mapping(target = "size", source = "file.size")
    @Mapping(target = "createdAt", source = "file.createdAt")
    @Mapping(target = "url", source = "url")
}