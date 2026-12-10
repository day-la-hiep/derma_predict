package vn.derma.clinical.client;

import lombok.extern.slf4j.Slf4j;
import java.util.Map;

import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.common.Http11;
import vn.derma.clinical.config.DermaProperties;

/** Lần khám thuộc encounter service; clinical chỉ giữ id lần khám trên lịch hẹn. */
@Component
@Slf4j
public class EncounterClient {

    public record EncounterRef(String id, String status) {
    }

    private final RestClient http;

    public EncounterClient(DermaProperties properties, RestClient.Builder builder) {
        this.http = Http11.apply(builder).baseUrl(properties.encounterUrl()).defaultHeader("X-Internal-Key", properties.internalApiKey()).build();
    }

    /** Encounter trả lần khám cũ nếu lịch này đã có, nên gọi lại khi tiếp nhận lại không sao. */
    public String open(String appointmentId, String patientProfileId, String doctorId) {
        try {
            ApiResponse<EncounterRef> body = http.post().uri("/internal/encounters")
                    .body(Map.of("appointment_id", appointmentId, "patient_profile_id", patientProfileId, "doctor_id", doctorId))
                    .retrieve().body(new ParameterizedTypeReference<ApiResponse<EncounterRef>>() {
                    });
            if (body == null || body.data() == null) {
                throw AppException.badGateway("Dịch vụ lần khám trả về rỗng.");
            }
            return body.data().id();
        } catch (RestClientException e) {
            log.error("Không mở được lần khám cho lịch hẹn {}", appointmentId, e);
            throw AppException.badGateway("Không mở được lần khám (dịch vụ lần khám không phản hồi).");
        }
    }
}
