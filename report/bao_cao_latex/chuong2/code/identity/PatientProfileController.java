package vn.derma.identity.controller;

public class PatientProfileController {

    private final PatientProfileService profiles;
    private final PatientProfileRepository profileRepository;
    private final IdentityMapper mapper;

    @GetMapping("/api/v1/patient-profiles")
    ApiResponse<List<PatientProfileOutput>> list(@CurrentUser AuthenticatedUser user) {
        // liệt kê hồ sơ bệnh nhân của tài khoản đang đăng nhập
    }

    @PostMapping("/api/v1/patient-profiles")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<PatientProfileOutput> create(@CurrentUser AuthenticatedUser user, @Valid @RequestBody CreatePatientProfileInput body) {
        // tạo hồ sơ bệnh nhân mới cho tài khoản
    }

    @PatchMapping("/api/v1/patient-profiles/{profileId}")
    ApiResponse<PatientProfileOutput> update(@CurrentUser AuthenticatedUser user, @PathVariable String profileId, @Valid @RequestBody UpdatePatientProfileInput body) {
        // cập nhật thông tin một hồ sơ bệnh nhân
    }

    @DeleteMapping("/api/v1/patient-profiles/{profileId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        // xoá hồ sơ bệnh nhân thuộc tài khoản
    }

    @GetMapping("/internal/patient-profiles")
    ApiResponse<List<ProfileDetail>> getProfiles(@RequestParam("ids") String ids) {
        // lấy nhiều hồ sơ theo danh sách id (nội bộ)
    }
}