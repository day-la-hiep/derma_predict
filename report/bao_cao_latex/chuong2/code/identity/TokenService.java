package vn.derma.identity.service;

public class TokenService {

    public TokenService(DermaProperties properties) {
        // khởi tạo TokenService với các phụ thuộc được tiêm
    }

    public String createAccessToken(String userId, String username, String role) {
        // ký access token chứa userId, username và role
    }

    public RefreshToken createRefreshToken(String userId) {
        // sinh refresh token ngẫu nhiên kèm thời hạn
    }

    public Claims parse(String token) {
        // giải mã và xác thực JWT
    }
}