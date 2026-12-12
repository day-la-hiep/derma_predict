package vn.derma.identity.service;

public class PatientProfileService {

    private final PatientProfileRepository profiles;
    private final EncounterClient encounters;
    private final IdentityMapper mapper;

    public List<PatientProfileOutput> list(String userId) {
        // lấy hồ sơ của tài khoản kèm fact và mô tả
    }

    @Transactional
    public PatientProfileOutput create(String userId, CreatePatientProfileInput input) {
        // tạo hồ sơ, kiểm tra số điện thoại và lưu fact
    }

    @Transactional
    public PatientProfileOutput update(String userId, String profileId, UpdatePatientProfileInput input) {
        // cập nhật hồ sơ và thay thế danh sách fact
    }

    @Transactional
    public void delete(String userId, String profileId) {
        // xoá hồ sơ nếu thuộc tài khoản
    }

    public vn.derma.identity.dto.PatientProfileDtos.ProfileDetail describe(PatientProfile p) {
        // dựng ProfileDetail từ hồ sơ
    }

}


