package vn.derma.conversation.controller;


public class ConversationController {

    private final ConversationService conversations;
    private final ConversationRepository conversationRepository;
    private final ConversationMapper mapper;

    @GetMapping("/api/v1/models")
    ApiResponse<List<ModelOption>> listModels() {
        // liệt kê model chat được phép dùng
    }

    @GetMapping("/api/v1/image-models")
    ApiResponse<List<ModelOption>> listImageModels() {
        // liệt kê model ảnh được phép dùng
    }

    @GetMapping("/api/v1/conversations")
    ApiResponse<List<ConversationOutput>> list(@CurrentUser AuthenticatedUser user) {
        // liệt kê hội thoại của người dùng
    }

    @PostMapping("/api/v1/conversations")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<ConversationOutput> create(@CurrentUser AuthenticatedUser user, @Valid @RequestBody CreateConversationInput body) {
        // tạo hội thoại mới
    }

    @GetMapping("/internal/conversations/{conversationId}")
    ApiResponse<ConversationInfo> getConversation(@PathVariable String conversationId) {
        // lấy thông tin hội thoại cho service khác (nội bộ)
    }
}