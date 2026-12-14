package vn.derma.conversation.client;

public class AiClient {

    public AiClient(DermaProperties properties, RestClient.Builder builder) {
        // khởi tạo AiClient với các phụ thuộc được tiêm
    }

    public void startTurn(TurnRequest request) {
        // gửi yêu cầu lượt chat sang ai_service
    }

    public boolean cancelTurn(String messageId) {
        // yêu cầu ai_service huỷ lượt đang chạy
    }
}