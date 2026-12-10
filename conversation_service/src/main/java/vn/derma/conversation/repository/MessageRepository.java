package vn.derma.conversation.repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.conversation.entity.Message;

public interface MessageRepository extends JpaRepository<Message, String> {

    List<Message> findByConversationIdOrderByCreatedAtAsc(String conversationId);

    /** Lượt AI đang chạy hoặc đang chờ người dùng trả lời `ask_user`: thay cho khoá Redis `active_turn` của core. */
    boolean existsByConversationIdAndRoleAndStatusIn(String conversationId, String role, Collection<String> statuses);

    Optional<Message> findFirstByConversationIdOrderByCreatedAtDesc(String conversationId);

    List<Message> findByRoleAndStatusInAndCreatedAtBefore(String role, Collection<String> statuses, java.time.Instant before);

    Optional<Message> findFirstByConversationIdAndRoleAndStatusOrderByCreatedAtDesc(String conversationId, String role, String status);

    Optional<Message> findFirstByConversationIdAndRoleAndStatusInOrderByCreatedAtDesc(String conversationId, String role, Collection<String> statuses);
}
