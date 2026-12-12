package vn.derma.conversation.controller;

public class StoredFileController {

    private final AttachmentStore store;
    private final StoredFileRepository files;
    private final MessageService messages;

    @PostMapping("/uploads")
    FileDto upload(@CurrentUser AuthenticatedUser user, @RequestParam("file") MultipartFile file) throws IOException {
        // kiểm tra định dạng, kích thước rồi lưu ảnh tải lên
    }

    // FE hiển thị ảnh bằng <img src=/api/v1/files/{id}/view>; chuyển hướng sang URL ký sẵn của MinIO
    @GetMapping("/files/{id}/view")
    ResponseEntity<Void> view(@PathVariable String id) {
        // chuyển hướng sang URL ký sẵn của file
    }
}


