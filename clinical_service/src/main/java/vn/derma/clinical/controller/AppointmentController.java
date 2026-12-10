package vn.derma.clinical.controller;

import lombok.AllArgsConstructor;
import java.io.IOException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.List;

import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import jakarta.validation.Valid;
import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.common.AuthenticatedUser;
import vn.derma.clinical.common.CurrentUser;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentImageOutput;
import vn.derma.clinical.dto.AppointmentDtos.AppointmentOutput;
import vn.derma.clinical.dto.AppointmentDtos.BookAppointmentInput;
import vn.derma.clinical.dto.AppointmentDtos.CancelAppointmentInput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentDetailOutput;
import vn.derma.clinical.dto.AppointmentDtos.DoctorAppointmentItemOutput;
import vn.derma.clinical.dto.AppointmentDtos.SlotOutput;
import vn.derma.clinical.service.ClinicalService;

/** Entity chính: Appointment (bệnh nhân đặt, lễ tân check-in, bác sĩ bắt đầu khám). `/internal/**` chỉ cho encounter service gọi. */
@RestController
@AllArgsConstructor
public class AppointmentController {

    private static final int MAX_RECEPTION_RANGE_DAYS = 100;

    private final ClinicalService service;

    @PostMapping("/api/v1/appointments")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<AppointmentOutput> book(@CurrentUser AuthenticatedUser user, @Valid @RequestBody BookAppointmentInput body) {
        return new ApiResponse<>(service.book(user.id(), body));
    }

    /** Mỗi lần một ảnh; FE gửi lần lượt sau khi đặt lịch thành công. */
    @PostMapping("/api/v1/appointments/{id}/images")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<AppointmentImageOutput> addImage(@CurrentUser AuthenticatedUser user, @PathVariable String id, @RequestParam("file") MultipartFile file) throws IOException {
        return new ApiResponse<>(service.addImage(user.id(), id, file.getOriginalFilename(), file.getContentType(), file.getBytes()));
    }

    @GetMapping("/api/v1/appointments/slots")
    // `user` chỉ để bắt buộc đăng nhập
    ApiResponse<List<SlotOutput>> listSlots(@CurrentUser AuthenticatedUser user,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) {
        return new ApiResponse<>(service.listSlots(date));
    }

    @GetMapping("/api/v1/appointments")
    ApiResponse<List<AppointmentOutput>> listMine(@CurrentUser AuthenticatedUser user) {
        return new ApiResponse<>(service.listMine(user.id()));
    }

    @PostMapping("/api/v1/appointments/{id}/cancel")
    ApiResponse<AppointmentOutput> cancelMine(@CurrentUser AuthenticatedUser user, @PathVariable String id, @Valid @RequestBody CancelAppointmentInput body) {
        return new ApiResponse<>(service.cancelMine(user.id(), id, body.reason()));
    }

    @GetMapping("/api/v1/doctor/appointments")
    ApiResponse<List<DoctorAppointmentItemOutput>> listForDoctor(@CurrentUser AuthenticatedUser user,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant start,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant end, @RequestParam(required = false) String status) {
        requireDoctor(user);
        return new ApiResponse<>(service.listForDoctor(user.id(), start, end, status));
    }

    @GetMapping("/api/v1/doctor/appointments/{id}")
    ApiResponse<DoctorAppointmentDetailOutput> detail(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        requireDoctor(user);
        return new ApiResponse<>(service.detail(user.id(), id));
    }

    @PostMapping("/api/v1/doctor/appointments/{id}/cancel")
    ApiResponse<DoctorAppointmentDetailOutput> cancelByDoctor(@CurrentUser AuthenticatedUser user, @PathVariable String id,
            @Valid @RequestBody CancelAppointmentInput body) {
        requireDoctor(user);
        return new ApiResponse<>(service.cancelByDoctor(user.id(), id, body.reason()));
    }

    @PostMapping("/api/v1/doctor/appointments/{id}/start")
    ApiResponse<DoctorAppointmentDetailOutput> start(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        requireDoctor(user);
        return new ApiResponse<>(service.startEncounter(user.id(), id));
    }

    @PostMapping("/api/v1/doctor/appointments/{id}/revert-start")
    ApiResponse<DoctorAppointmentDetailOutput> revertStart(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        requireDoctor(user);
        return new ApiResponse<>(service.revertStart(user.id(), id));
    }

    /** Mặc định 24 giờ kể từ `start` (FE gửi đầu ngày theo giờ địa phương); màn tra cứu gửi thêm `end`, tối đa 100 ngày. */
    @GetMapping("/api/v1/reception/appointments")
    ApiResponse<List<DoctorAppointmentItemOutput>> listForReception(@CurrentUser AuthenticatedUser user,
            @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant start,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant end) {
        requireReceptionist(user);
        Instant until = end == null ? start.plus(1, ChronoUnit.DAYS) : end;
        if (!until.isAfter(start) || until.isAfter(start.plus(MAX_RECEPTION_RANGE_DAYS, ChronoUnit.DAYS))) {
            throw AppException.invalid("Khoảng tra cứu phải từ 1 đến " + MAX_RECEPTION_RANGE_DAYS + " ngày.");
        }
        return new ApiResponse<>(service.listForReception(start, until));
    }

    @PostMapping("/api/v1/reception/appointments/{id}/check-in")
    ApiResponse<DoctorAppointmentItemOutput> checkIn(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        requireReceptionist(user);
        return new ApiResponse<>(service.checkIn(id));
    }

    /** Encounter báo lịch hoàn thành khi bác sĩ chốt phiếu kết luận. */
    @PostMapping("/internal/appointments/{id}/complete")
    ApiResponse<Void> complete(@PathVariable String id) {
        service.complete(id);
        return new ApiResponse<>(null);
    }

    private static void requireDoctor(AuthenticatedUser user) {
        if (!"doctor".equals(user.role())) {
            throw AppException.forbidden("Bạn không có quyền truy cập chức năng này (yêu cầu vai trò: doctor).");
        }
    }

    private static void requireReceptionist(AuthenticatedUser user) {
        if (!"receptionist".equals(user.role())) {
            throw AppException.forbidden("Bạn không có quyền truy cập chức năng này (yêu cầu vai trò: receptionist).");
        }
    }
}
