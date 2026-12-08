package vn.derma.conversation.controller;

import lombok.AllArgsConstructor;
import java.util.List;
import java.util.Map;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.conversation.common.ApiResponse;
import vn.derma.conversation.common.AppException;
import vn.derma.conversation.dto.MessageDtos.ConversationInfo;
import vn.derma.conversation.dto.MessageDtos.HistoryItem;
import vn.derma.conversation.dto.MessageDtos.MessageInfo;
import vn.derma.conversation.dto.MessageDtos.TurnResultInput;
import vn.derma.conversation.mapper.ConversationMapper;
import vn.derma.conversation.repository.ConversationRepository;
import vn.derma.conversation.service.MessageService;

/** Chỉ cho service khác (interceptor kiểm `X-Internal-Key`), không qua gateway. Danh sách ở services/contracts/README.md mục 3. */
@RestController
@RequestMapping("/internal")
@AllArgsConstructor
public class InternalController {

    private final ConversationRepository conversations;
    private final MessageService messages;
    private final ConversationMapper mapper;

    @GetMapping("/conversations/{conversationId}")
    ApiResponse<ConversationInfo> getConversation(@PathVariable String conversationId) {
        return conversations.findById(conversationId)
                .map(c -> new ApiResponse<>(mapper.toConversationInfo(c)))
                .orElseThrow(() -> AppException.notFound("hội thoại"));
    }

    /** clinical lấy nội dung tin để chép nguồn của fact và snapshot báo cáo kết luận. */
    @GetMapping("/messages")
    ApiResponse<List<MessageInfo>> getMessages(@RequestParam("ids") String ids) {
        return new ApiResponse<>(messages.describe(java.util.Arrays.stream(ids.split(",")).map(String::trim).filter(x -> !x.isEmpty()).toList()));
    }

    @GetMapping("/conversations/{conversationId}/history")
    ApiResponse<List<HistoryItem>> getHistory(@PathVariable String conversationId) {
        return new ApiResponse<>(messages.history(conversationId));
    }

    @PostMapping("/turns/{messageId}/result")
    ApiResponse<Void> postTurnResult(@PathVariable String messageId, @Valid @RequestBody TurnResultInput body) {
        messages.applyTurnResult(messageId, body);
        return new ApiResponse<>(null);
    }

    /** identity hỏi trước khi xoá hồ sơ: hồ sơ đã có kênh theo dõi chưa (chat AI không gắn hồ sơ nên không tính). */
    @GetMapping("/patients/{profileId}/has-data")
    ApiResponse<Map<String, Boolean>> hasData(@PathVariable String profileId) {
        return new ApiResponse<>(Map.of("has_data", conversations.existsByPatientProfileIdAndKind(profileId, "doctor_followup")));
    }

}
