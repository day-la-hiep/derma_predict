package vn.derma.clinical.controller;

import lombok.AllArgsConstructor;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.common.AuthenticatedUser;
import vn.derma.clinical.common.CurrentUser;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.service.AppointmentService;

/** Lễ tân: xem lịch đã xác nhận trong khoảng thời gian, check-in khi bệnh nhân đến hoặc đánh dấu không đến. */
@RestController
@RequestMapping("/api/v1/reception")
@AllArgsConstructor
public class ReceptionController {

    private static final int MAX_RANGE_DAYS = 100;

    private final AppointmentService service;

    /** Mặc định 24 giờ kể từ `start` (FE gửi đầu ngày theo giờ địa phương); màn tra cứu gửi thêm `end`, tối đa 100 ngày. */
    @GetMapping("/appointments")
    ApiResponse<List<DoctorAppointmentItemOutput>> list(@CurrentUser AuthenticatedUser user,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant start,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant end) {
        requireReceptionist(user);
        Instant until = end == null ? start.plus(1, ChronoUnit.DAYS) : end;
        if (!until.isAfter(start) || until.isAfter(start.plus(MAX_RANGE_DAYS, ChronoUnit.DAYS))) {
            throw AppException.invalid("Khoảng tra cứu phải từ 1 đến " + MAX_RANGE_DAYS + " ngày.");
        }
        return new ApiResponse<>(service.listForReception(start, until));
    }

    @PostMapping("/appointments/{id}/check-in")
    ApiResponse<DoctorAppointmentItemOutput> checkIn(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        requireReceptionist(user);
        return new ApiResponse<>(service.checkIn(id));
    }

    private static void requireReceptionist(AuthenticatedUser user) {
        if (!"receptionist".equals(user.role())) {
            throw AppException.forbidden("Bạn không có quyền truy cập chức năng này (yêu cầu vai trò: receptionist).");
        }
    }
}
