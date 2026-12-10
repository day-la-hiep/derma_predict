import type { DiagnosisCandidate, DiagnosisInput, DrugRow, Lesion, MotorSensoryRow, NerveRow, SignRow, TestFlag, TestParameter, TestRow } from "./types";

// Chỉ lựa chọn giao diện (giới, đơn vị, kết quả…). Thuật ngữ y khoa lấy từ Controlled Vocabulary qua useVocabulary
export const OPTIONS = {
  sex: ["Nam", "Nữ"],
  ageUnit: ["năm", "tháng"],
  states: ["Có thai", "Cho con bú", "Suy giảm miễn dịch", "Cơ địa dị ứng", "Đái tháo đường"],
  countRange: ["1", "2–5", ">5"],
  severity: ["Nhẹ", "Vừa", "Nặng"],
  durationUnit: ["ngày", "tuần", "tháng", "năm"],
  course: ["Cấp", "Mạn", "Tái phát", "Lan rộng dần", "Ổn định"],
  signResults: ["Bình thường", "Giảm", "Mất", "Dương tính", "Âm tính"],
  sensations: ["Nóng lạnh", "Đau", "Xúc giác"],
  methods: ["Bông", "Kim", "Ống nóng lạnh", "Đèn Wood", "Kính lúp"],
  when: ["Lần đầu", "Tái khám"],
  nerveSide: ["T", "P"],
  motorResults: ["Bình thường", "Giảm", "Mất"],
  response: ["Đỡ", "Không đỡ", "Nặng hơn"],
  specimens: ["Da", "Vảy", "Dịch", "Máu", "Lông, tóc", "Móng"],
  testResults: ["Dương tính", "Âm tính", "Không xác định"],
  laterality: ["Trái", "Phải", "Hai bên"],
} as const;

// Dấu hiệu sống của người lớn: `normal` là giới hạn bình thường hiện cạnh ô nhập (giáo trình không nêu số, đây là ngưỡng
// lâm sàng thông dụng; trẻ em khác), `min`/`max` chặn số nhập vô lý. Cân nặng không có giới hạn bình thường.
export const VITALS = {
  pulse: { label: "Mạch", unit: "lần/phút", normal: [60, 100], min: 20, max: 250 },
  temperature: { label: "Nhiệt độ", unit: "°C", normal: [36.5, 37.5], min: 30, max: 45 },
  systolic: { label: "Huyết áp tâm thu", unit: "mmHg", normal: [90, 139], min: 40, max: 300 },
  diastolic: { label: "Huyết áp tâm trương", unit: "mmHg", normal: [60, 89], min: 20, max: 200 },
  respiratoryRate: { label: "Nhịp thở", unit: "lần/phút", normal: [16, 20], min: 4, max: 80 },
  weight: { label: "Cân nặng", unit: "kg", normal: null, min: 0.5, max: 300 },
} as const satisfies Record<string, { label: string; unit: string; normal: readonly [number, number] | null; min: number; max: number }>;

export const STEPS = [
  { id: "patient", label: "Người bệnh", hint: "Thông tin người bệnh và các trạng thái sinh lý liên quan." },
  { id: "history", label: "Hỏi bệnh", hint: "Lý do khám, lời kể quá trình bệnh, tiền sử, điều trị, gia đình và tiếp xúc." },
  { id: "lesions", label: "Tổn thương", hint: "Mỗi nhóm tổn thương ghi riêng hình thái, vị trí, số lượng, số đo và tính chất khi sờ." },
  { id: "symptoms", label: "Thăm khám", hint: "Cơ năng da, niêm mạc; dấu hiệu khám; toàn thân (ý thức, tổng trạng, dấu hiệu sống, biểu hiện toàn thân)." },
  { id: "tests", label: "Cận lâm sàng", hint: "Ghi xét nghiệm đã thực hiện và kết quả; chưa có kết quả thì để chưa xác định." },
  { id: "notes", label: "Nhận định", hint: "Giả thuyết ban đầu của bác sĩ, không dùng làm bằng chứng tính điểm." },
] as const;

export type StepId = (typeof STEPS)[number]["id"];

export const DISCLAIMER =
  "Kết quả là gợi ý hỗ trợ dựa trên đối chiếu dữ kiện với tài liệu, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.";

const id = () => crypto.randomUUID();

export const newLesion = (): Lesion => ({
  id: id(), types: [], colors: [], surfaces: [], scale: "unknown", shape: [], borders: [], distribution: [], sites: [],
  length: "", width: "", diameter: "", other: "", count: "", palpation: [], depth: "", siteNotes: {},
});
export const newSign = (): SignRow => ({ id: id(), name: "", result: "", sensation: "", method: "", site: "", when: "" });
export const newNerve = (): NerveRow => ({ id: id(), nerve: "", side: "", enlarged: "unknown", tender: "unknown" });
export const newMotorSensory = (): MotorSensoryRow => ({ id: id(), site: "", result: "" });
export const newDrug = (): DrugRow => ({ id: id(), name: "", duration: "" });
export const newTest = (): TestRow => ({ id: id(), name: "", specimen: "", site: "", date: "", result: "", description: "", findings: [], parameters: [] });
export const newTestParameter = (): TestParameter => ({ name: "", value: "", unit: "", referenceRange: "", flag: "" });

export const TEST_FLAG_LABELS: Record<TestFlag, string> = { "": "Bình thường", low: "Thấp", high: "Cao", abnormal: "Bất thường" };

// "Bạch cầu 12.5 G/L (tham chiếu 4-10, cao)"
export function describeTestParameters(test: TestRow): string[] {
  return (test.parameters ?? []).filter((p) => p.name || p.value).map((p) => {
    const note = [p.referenceRange && `tham chiếu ${p.referenceRange}`, p.flag && TEST_FLAG_LABELS[p.flag].toLowerCase()].filter(Boolean).join(", ");
    return [p.name, p.value, p.unit].filter(Boolean).join(" ") + (note ? ` (${note})` : "");
  });
}

export const newDiagnosisInput = (): DiagnosisInput => ({
  patient: { age: "", ageUnit: "năm", sex: "", occupation: "", region: "", states: [] },
  lesions: [newLesion()],
  extent: { countRange: "", count: "", bsa: "" },
  symptoms: { items: {}, other: "", duration: "", durationUnit: "năm", course: "", systemic: [] },
  signs: [],
  nerves: [],
  motorSensory: [],
  history: { chiefComplaint: "", courseDescription: "", surgery: "", habits: "", diseases: [], drugs: [], treatments: "", response: "", allergies: [], exposures: [], contact: "unknown", contactWho: "", family: "" },
  tests: [],
  impression: "",
  general: { pulse: "", temperature: "", systolic: "", diastolic: "", respiratoryRate: "", weight: "" },
});

// Kết quả mẫu để dựng giao diện; thay bằng kết quả rank-diseases khi có endpoint cho bác sĩ
export const SAMPLE_CANDIDATES: DiagnosisCandidate[] = [
  {
    name: "Bệnh phong",
    score: 0.82,
    confidence: "vừa",
    matched: ["Giảm sắc tố", "Mất cảm giác tại tổn thương", "Diễn tiến mạn"],
    missing: ["Thần kinh ngoại biên to", "Rạch da tìm trực khuẩn"],
    contradicted: [],
  },
  {
    name: "Lang ben",
    score: 0.31,
    confidence: "thấp",
    matched: ["Giảm sắc tố"],
    missing: ["Soi KOH"],
    contradicted: ["Mất cảm giác tại tổn thương"],
  },
  {
    name: "Bạch biến",
    score: 0.26,
    confidence: "thấp",
    matched: ["Giảm sắc tố"],
    missing: ["Đèn Wood"],
    contradicted: ["Bề mặt khô"],
  },
];

export const BASIC_LESION_IDS = new Set(["macule", "papule", "plaque", "nodule", "weal", "vesicle", "bulla", "pustule", "crust", "scale", "erosion", "excoriation", "ulcer"].map((slug) => `Lesion:${slug}`));
