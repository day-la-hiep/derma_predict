package vn.derma.encounter.mapper;

public interface EncounterMapper {

    @Mapping(target = "id", source = "report.id")
    @Mapping(target = "diagnosis", source = "report.diagnosis")
    @Mapping(target = "notes", source = "report.notes")
    @Mapping(target = "isReferenceCase", source = "report.referenceCase")
    @Mapping(target = "doctorName", source = "report.doctorName")
    @Mapping(target = "createdAt", source = "report.createdAt")
    @Mapping(target = "encounterId", source = "report.encounter.id")
    @Mapping(target = "diagnosisCode", source = "report.diagnosisCode")
    @Mapping(target = "snapshot", source = "snapshot")
    @Mapping(target = "images", source = "images")
    // map báo cáo kèm snapshot và ảnh sang DTO
    FinalReportOutput toOutput(FinalReport report, Snapshot snapshot, List<PatientImageOutput> images);

    @Mapping(target = "allergies", source = "allergies")
    @Mapping(target = "medicalHistory", source = "medicalHistory")
    // đóng băng hồ sơ bệnh nhân vào snapshot
    SnapshotProfile toSnapshotProfile(ProfileDetail profile, String allergies, String medicalHistory);
}