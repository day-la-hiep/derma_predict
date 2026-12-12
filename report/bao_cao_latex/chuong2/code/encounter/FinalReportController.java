package vn.derma.encounter.controller;

public class FinalReportController {

    private final EncounterService service;

    @GetMapping("/api/v1/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<PatientFinalReportOutput>> listForPatient(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        // liệt kê báo cáo cho bệnh nhân
    }

    @GetMapping("/api/v1/doctor/final-reports")
    ApiResponse<List<FinalReportItemOutput>> listMine(@CurrentUser AuthenticatedUser user, @RequestParam(defaultValue = "") String q) {
        // liệt kê báo cáo bác sĩ đã chốt
    }

    @GetMapping("/api/v1/doctor/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<FinalReportOutput>> listForProfile(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        // liệt kê báo cáo theo hồ sơ
    }
}


