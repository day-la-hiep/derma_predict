export { FinalReportDetail } from "./components/FinalReportDetail";
export { OriginBadge, UrgencyBadge } from "./components/FinalReportBadges";
export { useMyFinalReports } from "./hooks";
export { adaptDraft, adaptFinalReport, adaptPatient, doctorApi, errorMessage, toFinalizeBody } from "./api";
export { EMPTY_FINALIZE, FinalReportForm, isFinalizeComplete } from "./components/FinalReportForm";
export { patientSubtitle } from "./components/PatientProfileDetails";
export * from "./constants";
export { describeFactContext, isAbsentFact } from "./factContext";
export type * from "./types";

export { newReportSections, serializeReportSections } from "./report";
