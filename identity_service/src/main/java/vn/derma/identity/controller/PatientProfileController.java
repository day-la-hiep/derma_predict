package vn.derma.identity.controller;

import lombok.AllArgsConstructor;
import java.util.Arrays;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.identity.common.ApiResponse;
import vn.derma.identity.common.AppException;
import vn.derma.identity.common.AuthenticatedUser;
import vn.derma.identity.common.CurrentUser;
import vn.derma.identity.dto.PatientProfileDtos.CreatePatientProfileInput;
import vn.derma.identity.dto.PatientProfileDtos.PatientProfileOutput;
import vn.derma.identity.dto.PatientProfileDtos.ProfileDetail;
import vn.derma.identity.dto.PatientProfileDtos.ProfileRef;
import vn.derma.identity.dto.PatientProfileDtos.UpdatePatientProfileInput;
import vn.derma.identity.mapper.IdentityMapper;
import vn.derma.identity.repository.PatientProfileRepository;
import vn.derma.identity.service.PatientProfileService;

/** Entity chính: PatientProfile. `/patient-profiles/{id}/final-reports` thuộc clinical (gateway route theo đường dẫn dài hơn trước). */
@RestController
@AllArgsConstructor
public class PatientProfileController {

    private final PatientProfileService profiles;
    private final PatientProfileRepository profileRepository;
    private final IdentityMapper mapper;

    @GetMapping("/api/v1/patient-profiles")
    ApiResponse<List<PatientProfileOutput>> list(@CurrentUser AuthenticatedUser user) {
        return new ApiResponse<>(profiles.list(user.id()));
    }

    @PostMapping("/api/v1/patient-profiles")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<PatientProfileOutput> create(@CurrentUser AuthenticatedUser user, @Valid @RequestBody CreatePatientProfileInput body) {
        return new ApiResponse<>(profiles.create(user.id(), body));
    }

    @PatchMapping("/api/v1/patient-profiles/{profileId}")
    ApiResponse<PatientProfileOutput> update(@CurrentUser AuthenticatedUser user, @PathVariable String profileId,
            @Valid @RequestBody UpdatePatientProfileInput body) {
        return new ApiResponse<>(profiles.update(user.id(), profileId, body));
    }

    @DeleteMapping("/api/v1/patient-profiles/{profileId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        profiles.delete(user.id(), profileId);
    }

    /** Mọi hồ sơ của một tài khoản (clinical liệt kê lịch hẹn của người dùng). */
    @GetMapping("/internal/patient-profiles/by-user")
    ApiResponse<List<ProfileDetail>> getProfilesOfUser(@RequestParam("user_id") String userId) {
        return new ApiResponse<>(profileRepository.findByUserIdOrderByCreatedAtAsc(userId).stream()
                .map(profiles::describe).toList());
    }

    /** Thông tin nhiều hồ sơ cùng lúc (danh sách ca của bác sĩ); id không tồn tại thì bỏ qua. */
    @GetMapping("/internal/patient-profiles")
    ApiResponse<List<ProfileDetail>> getProfiles(@RequestParam("ids") String ids) {
        List<String> wanted = Arrays.stream(ids.split(",")).map(String::trim).filter(x -> !x.isEmpty()).toList();
        return new ApiResponse<>(profileRepository.findAllById(wanted).stream()
                .map(profiles::describe).toList());
    }

    /** Xác định hồ sơ thuộc tài khoản nào; 404 nếu không có hoặc không phải của tài khoản. */
    @GetMapping("/internal/patient-profiles/resolve")
    ApiResponse<ProfileRef> resolveProfile(@RequestParam("user_id") String userId, @RequestParam(name = "profile_id", required = false) String profileId) {
        return profiles.resolveOwned(userId, profileId)
                .map(p -> new ApiResponse<>(mapper.toProfileRef(p)))
                .orElseThrow(() -> AppException.notFound("hồ sơ bệnh nhân"));
    }
}
