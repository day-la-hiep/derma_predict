package vn.derma.clinical.controller;

public class AppointmentController {

    private final ClinicalService service;

    @PostMapping("/api/v1/appointments")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<AppointmentOutput> book(@CurrentUser AuthenticatedUser user, @Valid @RequestBody BookAppointmentInput body) {
        // đặt lịch hẹn mới
    }

    @GetMapping("/api/v1/appointments/slots")
    // `user` chỉ để bắt buộc đăng nhập
    ApiResponse<List<SlotOutput>> listSlots(@CurrentUser AuthenticatedUser user, @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) {
        // liệt kê khung giờ trống theo ngày
    }

    @GetMapping("/api/v1/appointments")
    ApiResponse<List<AppointmentOutput>> listMine(@CurrentUser AuthenticatedUser user) {
        // liệt kê lịch hẹn của bệnh nhân
    }

    @PostMapping("/api/v1/appointments/{id}/cancel")
    ApiResponse<AppointmentOutput> cancelMine(@CurrentUser AuthenticatedUser user, @PathVariable String id, @Valid @RequestBody CancelAppointmentInput body) {
        // bệnh nhân huỷ lịch hẹn
    }

    @GetMapping("/api/v1/doctor/appointments")
    ApiResponse<List<DoctorAppointmentItemOutput>> listForDoctor(@CurrentUser AuthenticatedUser user, @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant start, @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant end, @RequestParam(required = false) String status) {
        // liệt kê lịch hẹn của bác sĩ theo khoảng thời gian
    }

    @GetMapping("/api/v1/doctor/appointments/{id}")
    ApiResponse<DoctorAppointmentDetailOutput> detail(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        // xem chi tiết lịch hẹn cho bác sĩ
    }

    @PostMapping("/api/v1/doctor/appointments/{id}/cancel")
    ApiResponse<DoctorAppointmentDetailOutput> cancelByDoctor(@CurrentUser AuthenticatedUser user, @PathVariable String id, @Valid @RequestBody CancelAppointmentInput body) {
        // bác sĩ huỷ lịch hẹn
    }

    @PostMapping("/api/v1/doctor/appointments/{id}/start")
    ApiResponse<DoctorAppointmentDetailOutput> start(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        // bắt đầu ca khám
    }


    @GetMapping("/api/v1/reception/appointments")
    ApiResponse<List<DoctorAppointmentItemOutput>> listForReception(@CurrentUser AuthenticatedUser user, @RequestParam @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant start, @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) Instant end) {
        // liệt kê lịch hẹn cho lễ tân
    }

    @PostMapping("/api/v1/reception/appointments/{id}/check-in")
    ApiResponse<DoctorAppointmentItemOutput> checkIn(@CurrentUser AuthenticatedUser user, @PathVariable String id) {
        // đánh dấu bệnh nhân đã đến
    }

    @PostMapping("/internal/appointments/{id}/complete")
    ApiResponse<Void> complete(@PathVariable String id) {
        // đánh dấu hoàn thành lịch hẹn
    }
}