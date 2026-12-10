package vn.derma.identity.controller;

import lombok.AllArgsConstructor;
import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.identity.common.ApiResponse;
import vn.derma.identity.common.AppException;
import vn.derma.identity.common.AuthenticatedUser;
import vn.derma.identity.common.CurrentUser;
import vn.derma.identity.dto.AuthDtos.LoginInput;
import vn.derma.identity.dto.AuthDtos.RefreshTokenInput;
import vn.derma.identity.dto.AuthDtos.RegisterInput;
import vn.derma.identity.dto.AuthDtos.TokenPairOutput;
import vn.derma.identity.dto.AuthDtos.UpdateAccountInput;
import vn.derma.identity.dto.AuthDtos.UserRef;
import vn.derma.identity.dto.AuthDtos.UserSummaryOutput;
import vn.derma.identity.mapper.IdentityMapper;
import vn.derma.identity.repository.UserRepository;
import vn.derma.identity.service.AuthService;

/** Entity chính: User. `/internal/**` chỉ cho service khác gọi (interceptor kiểm `X-Internal-Key`). */
@RestController
@AllArgsConstructor
public class UserController {

    private final AuthService auth;
    private final UserRepository users;
    private final IdentityMapper mapper;

    @PostMapping("/api/v1/auth/register")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<TokenPairOutput> register(@Valid @RequestBody RegisterInput body) {
        return new ApiResponse<>(auth.register(body));
    }

    @PostMapping("/api/v1/auth/login")
    ApiResponse<TokenPairOutput> login(@Valid @RequestBody LoginInput body) {
        return new ApiResponse<>(auth.login(body));
    }

    @PostMapping("/api/v1/auth/refresh")
    ApiResponse<TokenPairOutput> refresh(@Valid @RequestBody RefreshTokenInput body) {
        return new ApiResponse<>(auth.refresh(body.refreshToken()));
    }

    @PostMapping("/api/v1/auth/logout")
    ApiResponse<Map<String, String>> logout(@Valid @RequestBody RefreshTokenInput body) {
        auth.logout(body.refreshToken());
        return new ApiResponse<>(Map.of("message", "Đăng xuất thành công."));
    }

    @GetMapping("/api/v1/auth/me")
    ApiResponse<UserSummaryOutput> getAccount(@CurrentUser AuthenticatedUser user) {
        return new ApiResponse<>(auth.getAccount(user.id()));
    }

    @PatchMapping("/api/v1/auth/me")
    ApiResponse<UserSummaryOutput> updateAccount(@CurrentUser AuthenticatedUser user, @Valid @RequestBody UpdateAccountInput body) {
        return new ApiResponse<>(auth.updateAccount(user.id(), body));
    }

    /** Tên và vai trò của tài khoản (clinical lưu sẵn tên bác sĩ khi nhận ca). */
    @GetMapping("/internal/users/{userId}")
    ApiResponse<UserRef> getUser(@PathVariable String userId) {
        return users.findById(userId)
                .map(u -> new ApiResponse<>(mapper.toUserRef(u, auth.getRole(u.id))))
                .orElseThrow(() -> AppException.notFound("tài khoản"));
    }
}
