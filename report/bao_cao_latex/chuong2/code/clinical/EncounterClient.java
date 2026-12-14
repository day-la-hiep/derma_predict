package vn.derma.clinical.client;

public class EncounterClient {

    public EncounterClient(DermaProperties properties, RestClient.Builder builder) {
        // khởi tạo EncounterClient với các phụ thuộc được tiêm
    }

    public String open(String appointmentId, String patientProfileId, String doctorId) {
        // mở encounter mới bên encounter service
    }
}