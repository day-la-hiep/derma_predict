package vn.derma.conversation.mapper;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.mapstruct.Mapper;
import org.mapstruct.Mapping;

import vn.derma.conversation.dto.MessageDtos.ConversationInfo;
import vn.derma.conversation.dto.MessageDtos.HistoryItem;
import vn.derma.conversation.dto.ConversationDtos.ConversationOutput;
import vn.derma.conversation.entity.Conversation;
import vn.derma.conversation.dto.MessageDtos.FileDto;
import vn.derma.conversation.dto.MessageDtos.MessageInfo;
import vn.derma.conversation.dto.MessageDtos.MessageOutput;
import vn.derma.conversation.entity.Message;
import vn.derma.conversation.entity.StoredFile;

/** Entity → DTO. */
@Mapper
public interface ConversationMapper {

    ConversationOutput toConversationOutput(Conversation conversation);

    @Mapping(target = "id", source = "message.id")
    @Mapping(target = "conversationId", source = "message.conversationId")
    @Mapping(target = "sender", source = "message.sender")
    @Mapping(target = "content", source = "message.content")
    @Mapping(target = "status", source = "message.status")
    @Mapping(target = "createdAt", source = "message.createdAt")
    @Mapping(target = "metadata", source = "metadata")
    MessageOutput toMessageOutput(Message message, Map<String, Object> metadata);

    @Mapping(target = "id", source = "message.id")
    @Mapping(target = "conversationId", source = "message.conversationId")
    @Mapping(target = "sender", source = "message.sender")
    @Mapping(target = "content", source = "message.content")
    @Mapping(target = "createdAt", source = "message.createdAt")
    @Mapping(target = "files", source = "files")
    MessageInfo toMessageInfo(Message message, List<FileDto> files);

    @Mapping(target = "fileName", source = "file.fileName")
    @Mapping(target = "storageKey", source = "file.storageKey")
    @Mapping(target = "contentType", source = "file.contentType")
    @Mapping(target = "size", source = "file.size")
    @Mapping(target = "createdAt", source = "file.createdAt")
    @Mapping(target = "url", source = "url")
    FileDto toFileDto(StoredFile file, String url);

    ConversationInfo toConversationInfo(Conversation conversation);

    HistoryItem toHistoryItem(Message message);

    default String toText(Instant value) {
        return value == null ? null : value.toString();
    }
}
