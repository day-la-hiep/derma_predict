package vn.derma.encounter.controller;

import lombok.AllArgsConstructor;
import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import vn.derma.encounter.common.ApiResponse;
import vn.derma.encounter.common.AppException;
import vn.derma.encounter.common.AuthenticatedUser;
import vn.derma.encounter.common.CurrentUser;
import vn.derma.encounter.dto.EncounterDtos.FinalReportItemOutput;
import vn.derma.encounter.dto.EncounterDtos.FinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientFinalReportOutput;
import vn.derma.encounter.service.EncounterService;

/** Entity chính: FinalReport (phiếu kết luận đã chốt, thuộc aggregate Encounter); chỉ đọc. */
@RestController
@AllArgsConstructor
public class FinalReportController {

    private final EncounterService service;

    @GetMapping("/api/v1/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<PatientFinalReportOutput>> listForPatient(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        return new ApiResponse<>(service.listForPatient(user.id(), profileId));
    }

    @GetMapping("/api/v1/doctor/final-reports")
    ApiResponse<List<FinalReportItemOutput>> listMine(@CurrentUser AuthenticatedUser user, @RequestParam(defaultValue = "") String q) {
        EncounterController.requireDoctor(user);
        if (q.length() > 100) {
            throw AppException.invalid("Từ khoá tối đa 100 ký tự.");
        }
        return new ApiResponse<>(service.listMine(user.id(), q));
    }

    @GetMapping("/api/v1/doctor/patient-profiles/{profileId}/final-reports")
    ApiResponse<List<FinalReportOutput>> listForProfile(@CurrentUser AuthenticatedUser user, @PathVariable String profileId) {
        EncounterController.requireDoctor(user);
        return new ApiResponse<>(service.listForProfile(profileId));
    }
}
