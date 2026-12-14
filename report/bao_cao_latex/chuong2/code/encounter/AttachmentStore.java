package vn.derma.encounter.service;

public class AttachmentStore {

    private final MinioClient minio;
    private final String bucket;

    public AttachmentStore(DermaProperties properties) {
        // khởi tạo AttachmentStore với các phụ thuộc được tiêm
    }

    public void put(String key, byte[] data, String contentType) {
        // lưu bytes vào MinIO
    }

    public void remove(String key) throws Exception {
        // xoá object ảnh khỏi MinIO
    }

    public String presignedUrl(String key) {
        // tạo URL có hạn để tải file
    }
}