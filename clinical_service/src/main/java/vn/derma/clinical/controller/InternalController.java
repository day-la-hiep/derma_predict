package vn.derma.clinical.controller;

import lombok.AllArgsConstructor;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import vn.derma.clinical.common.ApiResponse;
import vn.derma.clinical.dto.ClinicalDtos.HasData;
import vn.derma.clinical.repository.FinalizeReportRepository;

/** Chỉ cho service khác (interceptor kiểm `X-Internal-Key`), không qua gateway. Danh sách ở services/contracts/README.md mục 3. */
@RestController
@RequestMapping("/internal")
@AllArgsConstructor
public class InternalController {

    private final FinalizeReportRepository reports;



    /** identity hỏi trước khi xoá hồ sơ: đã có báo cáo kết luận chưa. */
    @GetMapping("/patients/{profileId}/has-data")
    ApiResponse<HasData> hasData(@PathVariable String profileId) {
        return new ApiResponse<>(new HasData(reports.existsByPatientProfileId(profileId)));
    }
}
