package vn.derma.encounter.client;

import lombok.extern.slf4j.Slf4j;

import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import vn.derma.encounter.common.AppException;
import vn.derma.encounter.common.Http11;
import vn.derma.encounter.config.DermaProperties;

/** Lịch hẹn thuộc clinical: báo lịch hoàn thành khi chốt lần khám. */
@Component
@Slf4j
public class ClinicalClient {

    private final RestClient http;

    public ClinicalClient(DermaProperties properties, RestClient.Builder builder) {
        this.http = Http11.apply(builder).baseUrl(properties.clinicalUrl()).defaultHeader("X-Internal-Key", properties.internalApiKey()).build();
    }

    /** Gọi trước khi lưu phiếu; clinical nhận lại nhiều lần không sao (lịch đã done thì giữ nguyên). */
    public void completeAppointment(String appointmentId) {
        try {
            http.post().uri("/internal/appointments/{id}/complete", appointmentId).retrieve().toBodilessEntity();
        } catch (RestClientException e) {
            log.error("Không chuyển được lịch hẹn {} sang hoàn thành", appointmentId, e);
            throw AppException.badGateway("Không cập nhật được lịch hẹn (dịch vụ lịch khám không phản hồi), chưa chốt gì. Hãy thử lại.");
        }
    }
}
