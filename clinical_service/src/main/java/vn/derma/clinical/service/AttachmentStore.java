package vn.derma.clinical.service;

import java.io.ByteArrayInputStream;
import java.util.concurrent.TimeUnit;

import org.springframework.stereotype.Component;

import io.minio.GetPresignedObjectUrlArgs;
import io.minio.MinioClient;
import io.minio.PutObjectArgs;
import io.minio.http.Method;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.config.DermaProperties;

/** Ảnh đặt lịch trên MinIO (bucket dùng chung, khoá dưới `appointment/`). Bucket phải có sẵn: service không tự tạo bucket. */
@Component
public class AttachmentStore {

    private static final int PRESIGNED_HOURS = 12;

    private final MinioClient minio;
    private final String bucket;

    public AttachmentStore(DermaProperties properties) {
        DermaProperties.Minio config = properties.minio();
        this.bucket = config.bucket();
        this.minio = MinioClient.builder()
                .endpoint((config.secure() ? "https://" : "http://") + config.endpoint())
                .credentials(config.accessKey(), config.secretKey())
                .build();
    }

    public void put(String key, byte[] data, String contentType) {
        try {
            minio.putObject(PutObjectArgs.builder().bucket(bucket).object(key)
                    .stream(new ByteArrayInputStream(data), data.length, -1).contentType(contentType).build());
        } catch (Exception e) {
            throw AppException.badGateway("Không lưu được ảnh (kho tệp không phản hồi hoặc chưa có bucket): " + e.getMessage());
        }
    }

    public String presignedUrl(String key) {
        try {
            return minio.getPresignedObjectUrl(GetPresignedObjectUrlArgs.builder().method(Method.GET).bucket(bucket).object(key)
                    .expiry(PRESIGNED_HOURS, TimeUnit.HOURS).build());
        } catch (Exception e) {
            throw AppException.badGateway("Không tạo được liên kết ảnh: " + e.getMessage());
        }
    }
}
