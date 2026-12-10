package vn.derma.encounter.controller;

import lombok.AllArgsConstructor;

import org.springframework.http.HttpStatus;
import java.io.IOException;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import jakarta.validation.Valid;
import vn.derma.encounter.client.IdentityClient;
import vn.derma.encounter.common.ApiResponse;
import vn.derma.encounter.common.AppException;
import vn.derma.encounter.common.AuthenticatedUser;
import vn.derma.encounter.common.CurrentUser;
import vn.derma.encounter.dto.EncounterDtos.EncounterDraftOutput;
import vn.derma.encounter.dto.EncounterDtos.EncounterRefOutput;
import vn.derma.encounter.dto.EncounterDtos.ClinicalNotesInput;
import vn.derma.encounter.dto.EncounterDtos.ClinicalNotesOutput;
import vn.derma.encounter.dto.EncounterDtos.FinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.FinalizeInput;
import vn.derma.encounter.dto.EncounterDtos.HasData;
import vn.derma.encounter.dto.EncounterDtos.OpenEncounterInput;
import vn.derma.encounter.dto.EncounterDtos.PatientImageOutput;
import vn.derma.encounter.service.EncounterService;

/** Entity chính: Encounter (gốc aggregate): mở lần khám, nháp form khám, chốt. `/internal/**` chỉ cho service khác gọi. */
@RestController
@AllArgsConstructor
public class EncounterController {

    private final EncounterService service;
    private final IdentityClient identity;

    /** clinical gọi khi bác sĩ bắt đầu khám một lịch đã check-in. */
    @PostMapping("/internal/encounters")
    ApiResponse<EncounterRefOutput> open(@Valid @RequestBody OpenEncounterInput body) {
        return new ApiResponse<>(service.open(body));
    }

    /** identity hỏi trước khi xoá hồ sơ: hồ sơ đã có lần khám chưa. */
    @GetMapping("/internal/patients/{profileId}/has-data")
    ApiResponse<HasData> hasData(@PathVariable String profileId) {
        return new ApiResponse<>(new HasData(service.hasData(profileId)));
    }

    @GetMapping("/api/v1/doctor/encounters/{encounterId}/clinical-notes")
    ApiResponse<ClinicalNotesOutput> clinicalNotes(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        requireDoctor(user);
        return new ApiResponse<>(service.clinicalNotes(encounterId, user.id()));
    }

    @PutMapping("/api/v1/doctor/encounters/{encounterId}/clinical-notes")
    ApiResponse<ClinicalNotesOutput> saveClinicalNotes(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody ClinicalNotesInput body) {
        requireDoctor(user);
        return new ApiResponse<>(service.saveClinicalNotes(encounterId, user.id(), body.clinicalNotes(), body.reportOutput()));
    }

    /** Mỗi lần một ảnh; FE gọi lần lượt khi bác sĩ chọn nhiều ảnh. */
    @PostMapping("/api/v1/doctor/encounters/{encounterId}/images")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<PatientImageOutput> addImage(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @RequestParam("file") MultipartFile file) throws IOException {
        requireDoctor(user);
        return new ApiResponse<>(service.addImage(encounterId, user.id(), file.getOriginalFilename(), file.getContentType(), file.getBytes()));
    }

    @DeleteMapping("/api/v1/doctor/encounters/{encounterId}/images/{imageId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void removeImage(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @PathVariable String imageId) {
        requireDoctor(user);
        service.removeImage(encounterId, user.id(), imageId);
    }

    @GetMapping("/api/v1/doctor/encounters/{encounterId}/finalize-draft")
    ApiResponse<EncounterDraftOutput> draftForEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId) {
        requireDoctor(user);
        return new ApiResponse<>(service.draftForEncounter(encounterId, user.id()));
    }

    @PostMapping("/api/v1/doctor/encounters/{encounterId}/finalize")
    @ResponseStatus(HttpStatus.CREATED)
    ApiResponse<FinalReportOutput> finalizeEncounter(@CurrentUser AuthenticatedUser user, @PathVariable String encounterId, @Valid @RequestBody FinalizeInput body) {
        requireDoctor(user);
        String doctorName = identity.getUser(user.id()).map(IdentityClient.UserRef::fullName).orElse(null);
        return new ApiResponse<>(service.finalizeEncounter(encounterId, user.id(), doctorName, body));
    }

    static void requireDoctor(AuthenticatedUser user) {
        if (!"doctor".equals(user.role())) {
            throw AppException.forbidden("Bạn không có quyền truy cập chức năng này (yêu cầu vai trò: doctor).");
        }
    }
}
