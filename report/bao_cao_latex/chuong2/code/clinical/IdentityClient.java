package vn.derma.clinical.client;


public class IdentityClient {

    public IdentityClient(DermaProperties properties, RestClient.Builder builder) {
        // khởi tạo IdentityClient với các phụ thuộc được tiêm
    }

    public java.util.List<ProfileDetail> listProfilesOfUser(String userId) {
        // lấy hồ sơ của một tài khoản
    }

    public java.util.Map<String, ProfileDetail> getProfiles(java.util.Collection<String> profileIds) {
        // lấy nhiều hồ sơ bệnh nhân từ identity service
    }

    public Optional<ProfileRef> resolveProfile(String userId, String profileId) {
        // xác định hồ sơ thuộc tài khoản
    }
}