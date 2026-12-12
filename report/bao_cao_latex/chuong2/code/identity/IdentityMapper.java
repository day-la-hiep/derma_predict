package vn.derma.identity.mapper;

public interface IdentityMapper {

    @Mapping(target = "gender", expression = "java(Gender.fromValue(user.gender))")
    @Mapping(target = "role", source = "role")
    // map User kèm role sang UserSummaryOutput
    UserSummaryOutput toSummary(User user, String role);

    @Mapping(target = "longTermFacts", source = "facts")
    // map hồ sơ bệnh nhân kèm danh sách fact sang DTO
    PatientProfileOutput toOutput(PatientProfile profile, List<ProfileFactOutput> facts);

    // map hồ sơ sang tham chiếu id và tên
    ProfileRef toProfileRef(PatientProfile profile);

}