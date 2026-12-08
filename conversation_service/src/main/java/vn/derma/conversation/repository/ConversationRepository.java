package vn.derma.conversation.repository;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

import vn.derma.conversation.entity.Conversation;

public interface ConversationRepository extends JpaRepository<Conversation, String> {

    List<Conversation> findByUserIdAndKindOrderByCreatedAtDesc(String userId, String kind);

    Optional<Conversation> findByIdAndUserId(String id, String userId);

    boolean existsByPatientProfileIdAndKind(String patientProfileId, String kind);
}
