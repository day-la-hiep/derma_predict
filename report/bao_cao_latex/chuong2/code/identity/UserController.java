package vn.derma.identity.controller;

public class UserController {

    private final AuthService auth;
    private final UserRepository users;
    private final IdentityMapper mapper;

    @PostMapping("/api/v1/auth/register")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<TokenPairOutput> register(@Valid @RequestBody RegisterInput body) {
        // đăng ký tài khoản mới
    }

    @PostMapping("/api/v1/auth/login")
    ApiResponse<TokenPairOutput> login(@Valid @RequestBody LoginInput body) {
        // đăng nhập và trả về cặp token
    }

    @PostMapping("/api/v1/auth/refresh")
    ApiResponse<TokenPairOutput> refresh(@Valid @RequestBody RefreshTokenInput body) {
        // đổi refresh token lấy cặp token mới
    }

    @PostMapping("/api/v1/auth/logout")
    ApiResponse<Map<String, String>> logout(@Valid @RequestBody RefreshTokenInput body) {
        // thu hồi refresh token khi đăng xuất
    }

    @GetMapping("/api/v1/auth/me")
    ApiResponse<UserSummaryOutput> getAccount(@CurrentUser AuthenticatedUser user) {
        // lấy thông tin tài khoản đang đăng nhập
    }

    @PatchMapping("/api/v1/auth/me")
    ApiResponse<UserSummaryOutput> updateAccount(@CurrentUser AuthenticatedUser user, @Valid @RequestBody UpdateAccountInput body) {
        // cập nhật tên hiển thị và mật khẩu
    }

    @GetMapping("/internal/users/{userId}")
    ApiResponse<UserRef> getUser(@PathVariable String userId) {
        // lấy người dùng theo id cho service khác (nội bộ)
    }
}