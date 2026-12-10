// Có / Không / Chưa ghi nhận: "không" là dữ kiện âm tính, "chưa ghi nhận" thì bỏ qua khi so khớp
export type Tri = "yes" | "no" | "unknown";

export interface PatientInfo {
  age: string;
  ageUnit: string;
  sex: string;
  occupation: string;
  region: string;
  states: string[];
}

// trường thuật ngữ y khoa lưu ID value của Controlled Vocabulary (xem vocabulary.ts); trường khác là lựa chọn giao diện
export interface Lesion {
  id: string;
  types: string[];
  colors: string[];
  surfaces: string[];
  scale: Tri;
  shape: string[];
  borders: string[];
  distribution: string[];
  sites: string[];
  length: string;
  width: string;
  diameter: string;
  other: string;
  count: string;
  palpation: string[];
  depth: string;
  // vị trí là vùng trong danh mục BodySite; bên và chi tiết cụ thể hơn ghi kèm theo từng vùng
  siteNotes: Record<string, SiteNote>;
}

export interface SiteNote {
  laterality: string;
  detail: string;
}

export interface Extent {
  countRange: string;
  count: string;
  bsa: string;
}

export interface SymptomEntry {
  state: Tri;
  severity: string;
}

export interface Symptoms {
  items: Record<string, SymptomEntry>;
  other: string;
  duration: string;
  durationUnit: string;
  course: string;
  systemic: string[];
}

export interface SignRow {
  id: string;
  name: string;
  result: string;
  sensation: string;
  method: string;
  site: string;
  when: string;
}

export interface NerveRow {
  id: string;
  side: string;
  nerve: string;
  enlarged: Tri;
  tender: Tri;
}

export interface MotorSensoryRow {
  id: string;
  site: string;
  result: string;
}

export interface DrugRow {
  id: string;
  name: string;
  duration: string;
}

export interface History {
  chiefComplaint: string;
  courseDescription: string;
  surgery: string;
  habits: string;
  diseases: string[];
  drugs: DrugRow[];
  treatments: string;
  response: string;
  allergies: string[];
  exposures: string[];
  contact: Tri;
  contactWho: string;
  family: string;
}

export type TestFlag = "" | "low" | "high" | "abnormal";

/** Một chỉ số của xét nghiệm; `flag` do bác sĩ đánh dấu so với khoảng tham chiếu, rỗng = bình thường */
export interface TestParameter {
  name: string;
  value: string;
  unit: string;
  referenceRange: string;
  flag: TestFlag;
}

export interface TestRow {
  id: string;
  name: string;
  specimen: string;
  site: string;
  date: string;
  result: string;
  description: string;
  findings: string[];
  parameters: TestParameter[];
}

export interface DiagnosisInput {
  patient: PatientInfo;
  lesions: Lesion[];
  extent: Extent;
  symptoms: Symptoms;
  signs: SignRow[];
  nerves: NerveRow[];
  motorSensory: MotorSensoryRow[];
  history: History;
  tests: TestRow[];
  impression: string;
  general: GeneralExam;
}

// dấu hiệu sống theo khung bệnh án (giáo trình, mục 3.5.1)
export interface GeneralExam {
  pulse: string;
  temperature: string;
  systolic: string;
  diastolic: string;
  respiratoryRate: string;
  weight: string;
}

export interface DiagnosisCandidate {
  disease_id?: string;
  explanation?: string;
  additionalInformation?: string[];
  // null với bệnh chỉ do CNN đề xuất (graph chưa có mẫu khớp)
  evidence?: { title: string; original_page: number; quote: string } | null;
  name: string;
  // điểm tổng (0–1) = graph_weight + phần ảnh (cnn.weight, hoặc 1/K·0,5 khi CNN không có lớp cho bệnh)
  score: number;
  graph_score?: number;
  // phần điểm tri thức trong điểm tổng: 0,5 · graph_score / graph_score cao nhất (1 · khi chưa có ảnh)
  graph_weight?: number;
  // từng dữ kiện góp vào điểm graph: IDF dương khi khớp, âm khi trái tài liệu; cộng lại bằng graph_score
  score_parts?: { name: string; role: string; weight: number; evidence?: { title: string; original_page: number; quote: string } }[];
  // mã bệnh + bệnh cha, dùng để ghép với nhãn CNN
  graph_ids?: string[];
  // nhãn CNN ứng với bệnh (softmax cao nhất qua các ảnh), weight = 0,5·p; null khi CNN không có lớp cho bệnh này
  cnn?: { label: string; confidence: number; weight: number } | null;
  confidence: "thấp" | "vừa";
  matched: string[];
  missing: string[];
  contradicted: string[];
}

// đoạn tài liệu mà explanation/record trích dạng [E1]; backend chỉ trả nguồn được trích thật
export interface DiagnosisSource {
  id: string;
  title: string;
  section: string | null;
  pages: string | null;
  text: string;
  document_id: string | null;
  chunk_id: string | null;
  page_start: number | null;
  page_end: number | null;
}

// mục 3.6–3.10 khung bệnh án do LLM viết; trống nghĩa là tài liệu/dữ kiện không đủ để ghi
export interface MedicalRecord {
  summary: string;
  reasoning: string;
  definitive_diagnosis: string;
  stage_diagnosis: string;
  complication_diagnosis: string;
  differential_diagnosis: string[];
  suggested_tests: string[];
  local_treatment: string;
  systemic_treatment: string;
  surgical_treatment: string;
  follow_up: string;
  prognosis: string;
  prevention: string;
}

export interface DiagnosisPhoto {
  id: string;
  file: File;
}

export interface GeneratedDiagnosisReport {
  disease_id: string;
  diagnosis: string;
  record: MedicalRecord;
  sources: DiagnosisSource[];
  disclaimer: string;
}

export interface ExamReportDraft {
  sourceLinks?: import("@/features/doctor").ReportSourceLinks;
  reportSections: import("@/features/doctor").ReportSections;
  diagnosis: string;
  reasoning: string;
  description: string;
  notes: string;
  instructions: string[];
}
