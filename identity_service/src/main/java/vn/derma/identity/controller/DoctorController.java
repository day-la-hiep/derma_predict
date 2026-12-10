package vn.derma.identity.controller;

import lombok.AllArgsConstructor;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import vn.derma.identity.common.ApiResponse;
import vn.derma.identity.common.AuthenticatedUser;
import vn.derma.identity.common.CurrentUser;
import vn.derma.identity.entity.Doctor;
import vn.derma.identity.entity.User;
import vn.derma.identity.repository.DoctorRepository;
import vn.derma.identity.repository.UserRepository;

/** Entity chính: Doctor. Danh sách bác sĩ để bệnh nhân chọn khi đặt lịch (mọi người đã đăng nhập đều xem được). */
@RestController
@RequestMapping("/api/v1/doctors")
@AllArgsConstructor
public class DoctorController {

    public record DoctorOutput(String id, String fullName, String description) {
    }

    private final DoctorRepository doctors;
    private final UserRepository users;

    @GetMapping
    // `user` chỉ để bắt buộc đăng nhập
    ApiResponse<List<DoctorOutput>> list(@CurrentUser AuthenticatedUser user) {
        List<Doctor> all = doctors.findAll();
        Map<String, User> byId = users.findAllById(all.stream().map(d -> d.userId).toList()).stream().collect(Collectors.toMap(u -> u.id, Function.identity()));
        return new ApiResponse<>(all.stream().filter(d -> byId.containsKey(d.userId))
                .map(d -> new DoctorOutput(d.userId, byId.get(d.userId).fullName, d.description))
                .sorted(Comparator.comparing(DoctorOutput::fullName)).toList());
    }
}
