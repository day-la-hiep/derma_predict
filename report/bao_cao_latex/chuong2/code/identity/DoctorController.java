package vn.derma.identity.controller;

public class DoctorController {

    private final DoctorRepository doctors;
    private final UserRepository users;

    @GetMapping
    // `user` chỉ để bắt buộc đăng nhập
    ApiResponse<List<DoctorOutput>> list(@CurrentUser AuthenticatedUser user) {
        // liệt kê bác sĩ kèm tên hiển thị cho bộ lọc đặt lịch
    }
}