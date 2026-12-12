package vn.derma.encounter.controller;

public class EncounterController {

    private final EncounterService service;
    private final IdentityClient identity;

    @PostMapping("/internal/encounters")
    ApiResponse<EncounterRefOutput> open(@Valid @RequestBody OpenEncounterInput body) {
        // mở encounter cho lịch hẹn
    }


    @GetMapping("/api/v1/doctor/encounters/{encounterId}/clinical-notes")
    ApiResponse<ClinicalNotesOutput> clinicalNotes(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        // lấy ghi chú lâm sàng của encounter
    }

    @PutMapping("/api/v1/doctor/encounters/{encounterId}/clinical-notes")
    ApiResponse<ClinicalNotesOutput> saveClinicalNotes(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody ClinicalNotesInput body) {
        // lưu ghi chú lâm sàng
    }

    @PostMapping("/api/v1/doctor/encounters/{encounterId}/images")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<PatientImageOutput> addImage(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @RequestParam("file") MultipartFile file) throws IOException {
        // tải ảnh tổn thương
    }

    @DeleteMapping("/api/v1/doctor/encounters/{encounterId}/images/{imageId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void removeImage(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @PathVariable String imageId) {
        // xoá ảnh tổn thương
    }

    @GetMapping("/api/v1/doctor/encounters/{encounterId}/finalize-draft")
    ApiResponse<EncounterDraftOutput> draftForEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        // lấy bản nháp báo cáo của encounter
    }

    @PostMapping("/api/v1/doctor/encounters/{encounterId}/finalize")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<FinalReportOutput> finalizeEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody FinalizeInput body) {
        // chốt báo cáo kết luận
    }
}