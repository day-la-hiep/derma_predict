package vn.derma.encounter.mapper;

import java.time.Instant;
import java.util.List;

import org.mapstruct.Mapper;
import org.mapstruct.Mapping;

import vn.derma.encounter.client.IdentityClient.ProfileDetail;
import vn.derma.encounter.client.IdentityClient.ProfileFact;
import vn.derma.encounter.dto.EncounterDtos.DraftFactOutput;
import vn.derma.encounter.dto.EncounterDtos.FileDto;
import vn.derma.encounter.dto.EncounterDtos.FinalReportItemOutput;
import vn.derma.encounter.dto.EncounterDtos.FinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientFinalReportOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientImageOutput;
import vn.derma.encounter.dto.EncounterDtos.PatientProfileDto;
import vn.derma.encounter.dto.EncounterDtos.Snapshot;
import vn.derma.encounter.dto.EncounterDtos.SnapshotProfile;
import vn.derma.encounter.entity.FinalReport;
import vn.derma.encounter.entity.PatientImage;

/** Phiếu kết luận → DTO; snapshot (JSON, URL ảnh) và ảnh đã ký link do service dựng rồi truyền vào. */
@Mapper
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
    FinalReportOutput toOutput(FinalReport report, Snapshot snapshot, List<PatientImageOutput> images);

    @Mapping(target = ".", source = "report")
    @Mapping(target = "id", source = "report.id")
    @Mapping(target = "patient", source = "patient")
    FinalReportItemOutput toItem(FinalReportOutput report, PatientProfileDto patient);

    @Mapping(target = "encounterId", source = "encounter.id")
    PatientFinalReportOutput toPatientOutput(FinalReport report);

    @Mapping(target = "allergies", source = "allergies")
    @Mapping(target = "medicalHistory", source = "medicalHistory")
    SnapshotProfile toSnapshotProfile(ProfileDetail profile, String allergies, String medicalHistory);

    @Mapping(target = "allergies", source = "allergies")
    @Mapping(target = "medicalHistory", source = "medicalHistory")
    PatientProfileDto toPatient(ProfileDetail profile, String allergies, String medicalHistory);

    @Mapping(target = "sourceFactId", source = "id")
    DraftFactOutput toDraftFact(ProfileFact fact);

    @Mapping(target = "id", source = "image.id")
    @Mapping(target = "bodySite", source = "image.bodySite")
    @Mapping(target = "description", source = "image.description")
    @Mapping(target = "confirmedLabel", source = "image.confirmedLabel")
    @Mapping(target = "capturedAt", source = "image.capturedAt")
    @Mapping(target = "file", source = "file")
    PatientImageOutput toPatientImage(PatientImage image, FileDto file);

    default String toText(Instant value) {
        return value == null ? null : value.toString();
    }
}
