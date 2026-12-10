package vn.derma.conversation.controller;

import lombok.AllArgsConstructor;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.conversation.common.ApiResponse;
import vn.derma.conversation.common.AppException;
import vn.derma.conversation.common.AuthenticatedUser;
import vn.derma.conversation.common.CurrentUser;
import vn.derma.conversation.dto.ConversationDtos.ConversationOutput;
import vn.derma.conversation.dto.MessageDtos.ConversationInfo;
import vn.derma.conversation.dto.ConversationDtos.CreateConversationInput;
import vn.derma.conversation.dto.ConversationDtos.ModelOption;
import vn.derma.conversation.dto.ConversationDtos.UpdateConversationImageModelInput;
import vn.derma.conversation.dto.ConversationDtos.UpdateConversationModelInput;
import vn.derma.conversation.mapper.ConversationMapper;
import vn.derma.conversation.repository.ConversationRepository;
import vn.derma.conversation.service.ConversationService;

/** Entity chính: Conversation. `/internal/**` chỉ cho service khác gọi (interceptor kiểm `X-Internal-Key`). */
@RestController
@AllArgsConstructor
public class ConversationController {

    private final ConversationService conversations;
    private final ConversationRepository conversationRepository;
    private final ConversationMapper mapper;

    @GetMapping("/api/v1/models")
    ApiResponse<List<ModelOption>> listModels() {
        return new ApiResponse<>(conversations.listModels());
    }

    @GetMapping("/api/v1/image-models")
    ApiResponse<List<ModelOption>> listImageModels() {
        return new ApiResponse<>(conversations.listImageModels());
    }

    @GetMapping("/api/v1/conversations")
    ApiResponse<List<ConversationOutput>> list(@CurrentUser AuthenticatedUser user) {
        return new ApiResponse<>(conversations.list(user.id()));
    }

    @PostMapping("/api/v1/conversations")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<ConversationOutput> create(@CurrentUser AuthenticatedUser user, @Valid @RequestBody CreateConversationInput body) {
        return new ApiResponse<>(conversations.create(user.id(), body));
    }

    @PatchMapping("/api/v1/conversations/{conversationId}/model")
    ApiResponse<ConversationOutput> updateModel(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId,
            @Valid @RequestBody UpdateConversationModelInput body) {
        return new ApiResponse<>(conversations.updateModel(conversationId, user.id(), body.model()));
    }

    @PatchMapping("/api/v1/conversations/{conversationId}/image-model")
    ApiResponse<ConversationOutput> updateImageModel(@CurrentUser AuthenticatedUser user, @PathVariable String conversationId,
            @Valid @RequestBody UpdateConversationImageModelInput body) {
        return new ApiResponse<>(conversations.updateImageModel(conversationId, user.id(), body.imageModel()));
    }

    @GetMapping("/internal/conversations/{conversationId}")
    ApiResponse<ConversationInfo> getConversation(@PathVariable String conversationId) {
        return conversationRepository.findById(conversationId)
                .map(c -> new ApiResponse<>(mapper.toConversationInfo(c)))
                .orElseThrow(() -> AppException.notFound("hội thoại"));
    }
}
