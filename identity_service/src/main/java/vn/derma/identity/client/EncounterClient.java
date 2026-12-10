package vn.derma.identity.client;

import lombok.extern.slf4j.Slf4j;

import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import vn.derma.identity.common.Http11;
import vn.derma.identity.common.ApiResponse;
import vn.derma.identity.common.AppException;
import vn.derma.identity.config.DermaProperties;

/** Hỏi encounter hồ sơ đã có lần khám chưa (services/contracts/README.md mục 3). */
@Component
@Slf4j
public class EncounterClient {

    private record HasData(boolean hasData) {
    }


    private final RestClient http;

    public EncounterClient(DermaProperties properties, RestClient.Builder builder) {
        this.http = Http11.apply(builder).baseUrl(properties.encounterUrl()).defaultHeader("X-Internal-Key", properties.internalApiKey()).build();
    }

    public boolean hasPatientData(String profileId) {
        try {
            ApiResponse<HasData> body = http.get().uri("/internal/patients/{id}/has-data", profileId)
                    .retrieve().body(new ParameterizedTypeReference<>() {
                    });
            return body != null && body.data() != null && body.data().hasData();
        } catch (RestClientException e) {
            log.error("Không kiểm tra được dữ liệu khám của hồ sơ {}", profileId, e);
            throw AppException.badGateway("Không kiểm tra được dữ liệu liên kết của hồ sơ (dịch vụ lần khám không phản hồi).");
        }
    }
}
