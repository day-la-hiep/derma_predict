package vn.derma.clinical.controller;

import lombok.AllArgsConstructor;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.common.AppException;
import vn.derma.clinical.common.AuthenticatedUser;
import vn.derma.clinical.common.CurrentUser;
import vn.derma.clinical.client.IdentityClient;
import vn.derma.clinical.dto.FinalizeDtos.EncounterDraftOutput;
import vn.derma.clinical.dto.FinalizeDtos.ExamDraftInput;
import vn.derma.clinical.dto.FinalizeDtos.ExamDraftOutput;
import vn.derma.clinical.dto.FinalizeDtos.FinalizeInput;
import vn.derma.clinical.dto.FinalizeDtos.FinalReportItemOutput;
import vn.derma.clinical.dto.FinalizeDtos.FinalReportOutput;
import vn.derma.clinical.dto.FinalizeDtos.PatientFinalReportOutput;
import vn.derma.clinical.service.FinalReportService;

/** Báo cáo kết luận theo lần khám (encounter). */
@RestController
@RequestMapping("/api/v1")
@AllArgsConstructor
public class FinalizeController {

    private final FinalReportService service;
    private final IdentityClient identity;

    @GetMapping("/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<PatientFinalReportOutput>> listForPatient(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        return new ApiResponse<>(service.listForPatient(user.id(), profileId));
    }

    @GetMapping("/doctor/final-reports")
    ApiResponse<List<FinalReportItemOutput>> listMine(@CurrentUser AuthenticatedUser user, @RequestParam(defaultValue = "") String q) {
        requireDoctor(user);
        if (q.length() > 100) {
            throw AppException.invalid("Từ khoá tối đa 100 ký tự.");
        }
        return new ApiResponse<>(service.listMine(user.id(), q));
    }

    @GetMapping("/doctor/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<FinalReportOutput>> listForProfile(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        requireDoctor(user);
        return new ApiResponse<>(service.listForProfile(profileId));
    }


    @GetMapping("/doctor/encounters/{encounterId}/finalize-draft")
    ApiResponse<EncounterDraftOutput> draftForEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        requireDoctor(user);
        return new ApiResponse<>(service.draftForEncounter(encounterId, user.id()));
    }

    @GetMapping("/doctor/encounters/{encounterId}/exam-draft")
    ApiResponse<ExamDraftOutput> examDraft(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        requireDoctor(user);
        return new ApiResponse<>(service.examDraft(encounterId, user.id()));
    }

    @PutMapping("/doctor/encounters/{encounterId}/exam-draft")
    ApiResponse<ExamDraftOutput> saveExamDraft(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody ExamDraftInput body) {
        requireDoctor(user);
        return new ApiResponse<>(service.saveExamDraft(encounterId, user.id(), body.examInput(), body.reportOutput()));
    }

    @PostMapping("/doctor/encounters/{encounterId}/finalize")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<FinalReportOutput> finalizeEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody FinalizeInput body) {
        requireDoctor(user);
        return new ApiResponse<>(service.finalizeEncounter(encounterId, user.id(), doctorName(user), body));
    }

    /** Tên bác sĩ lưu cùng báo cáo để khỏi gọi identity mỗi lần liệt kê. */
    private String doctorName(AuthenticatedUser user) {
        return identity.getUser(user.id()).map(IdentityClient.UserRef::fullName).orElse(null);
    }

    private static void requireDoctor(AuthenticatedUser user) {
        if (!"doctor".equals(user.role())) {
            throw AppException.forbidden("Bạn không có quyền truy cập chức năng này (yêu cầu vai trò: doctor).");
        }
    }
}
