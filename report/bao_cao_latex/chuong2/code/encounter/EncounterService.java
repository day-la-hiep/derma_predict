package vn.derma.encounter.service;

public class EncounterService {
    private final EncounterRepository encounters;
    private final IdentityClient identity;
    private final ClinicalClient clinical;
    private final AttachmentStore store;
    private final EncounterMapper mapper;

    @Transactional
    public EncounterRefOutput open(OpenEncounterInput input) {
        // tạo encounter cho lịch hẹn
    }

    @Transactional(readOnly = true)
    public ClinicalNotesOutput clinicalNotes(String encounterId, String doctorId) {
        // đọc ghi chú lâm sàng của encounter
    }

    @Transactional
    public ClinicalNotesOutput saveClinicalNotes(String encounterId, String doctorId, Map<String, Object> clinicalNotes, Map<String, Object> reportOutput) {
        // lưu ghi chú lâm sàng và bản nháp báo cáo
    }

    @Transactional
    public PatientImageOutput addImage(String encounterId, String doctorId, String fileName, String contentType, byte[] data) {
        // lưu ảnh tổn thương vào MinIO và DB
    }

    @Transactional
    public void removeImage(String encounterId, String doctorId, String imageId) {
        // xoá ảnh tổn thương khỏi MinIO và DB
    }

    public EncounterDraftOutput draftForEncounter(String encounterId, String doctorId) {
        // dựng bản nháp báo cáo từ dữ liệu khám
    }

    public FinalReportOutput finalizeEncounter(String encounterId, String doctorId, String doctorName, FinalizeInput body) {
        // chốt báo cáo, lưu snapshot và đóng encounter
    }
}

