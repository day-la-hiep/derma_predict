package vn.derma.identity.service;

public class AuthService {

    private final UserRepository users;
    private final DoctorRepository doctors;
    private final AdminRepository admins;
    private final ReceptionistRepository receptionists;
    private final PatientProfileRepository profiles;
    private final TokenService tokens;
    private final IdentityMapper mapper;

    @Transactional
    public TokenPairOutput register(RegisterInput input) {
        // kiểm tra trùng tên, băm mật khẩu rồi tạo User và token
    }

    public TokenPairOutput login(LoginInput input) {
        // xác thực mật khẩu và cấp cặp token
    }

    public TokenPairOutput refresh(String refreshToken) {
        // kiểm tra refresh token trong Redis rồi cấp lại token
    }

    public void logout(String refreshToken) {
        // xoá refresh token khỏi Redis
    }

    public UserSummaryOutput getAccount(String userId) {
        // đọc tài khoản và role để trả về thông tin
    }

    @Transactional
    public UserSummaryOutput updateAccount(String userId, UpdateAccountInput input) {
        // cập nhật tên, mật khẩu và lưu lại
    }

    public String getRole(String userId) {
        // suy ra role của người dùng từ bảng vai trò
    }
}