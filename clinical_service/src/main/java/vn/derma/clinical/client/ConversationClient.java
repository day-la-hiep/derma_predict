package vn.derma.clinical.client;

import lombok.extern.slf4j.Slf4j;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.common.Http11;
import vn.derma.clinical.config.DermaProperties;

/** Gọi conversation: nội dung tin (nguồn của fact). */
@Component
@Slf4j
public class ConversationClient {

    public record FileInfo(String fileName, String storageKey, String contentType, Long size) {
    }

    public record MessageInfo(String id, String conversationId, String sender, String content, String createdAt, List<FileInfo> files) {
    }


    private final RestClient http;

    public ConversationClient(DermaProperties properties, RestClient.Builder builder) {
        this.http = Http11.apply(builder).baseUrl(properties.conversationUrl()).defaultHeader("X-Internal-Key", properties.internalApiKey()).build();
    }

    /** Tin theo id; conversation lỗi thì trả rỗng (fact vẫn lưu, chỉ thiếu nguồn) và ghi log. */
    public Map<String, MessageInfo> getMessages(Collection<String> ids) {
        if (ids.isEmpty()) {
            return Map.of();
        }
        try {
            ApiResponse<List<MessageInfo>> body = http.get().uri("/internal/messages?ids={ids}", String.join(",", ids)).retrieve()
                    .body(new ParameterizedTypeReference<ApiResponse<List<MessageInfo>>>() {
                    });
            Map<String, MessageInfo> out = new HashMap<>();
            if (body != null && body.data() != null) {
                body.data().forEach(m -> out.put(m.id(), m));
            }
            return out;
        } catch (RestClientException e) {
            log.warn("Không lấy được nội dung {} tin từ conversation", ids.size(), e);
            return Map.of();
        }
    }

}
