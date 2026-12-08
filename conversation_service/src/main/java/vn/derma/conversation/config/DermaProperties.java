package vn.derma.conversation.config;

import java.util.List;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "derma")
public record DermaProperties(Jwt jwt, String internalApiKey, String aiUrl, String identityUrl, List<String> models,
        String defaultModel, List<String> imageModels, String defaultImageModel, int streamReplaySeconds, int staleTurnMinutes, Minio minio) {

    public record Jwt(String secret) {
    }

    public record Minio(String endpoint, String accessKey, String secretKey, boolean secure, String bucket) {
    }
}
