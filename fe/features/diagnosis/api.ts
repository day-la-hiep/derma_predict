import { isAxiosError } from "axios";
import { api } from "@/services/client";
import type { DiagnosisCandidate, DiagnosisInput, DiagnosisPhoto, DiagnosisSource, GeneratedDiagnosisReport } from "./types";

export interface DiagnosisResult {
  candidates: DiagnosisCandidate[];
  sources?: DiagnosisSource[];
  imagePredictions?: { name: string; top: { disease: string; name?: string; confidence: number; disease_ids?: string[] }[]; warning: string | null }[];
  // xếp hạng chỉ theo điểm tri thức (graph), dài hơn danh sách cuối
  graph_ranking?: { disease_id: string; name: string; score: number }[];
  steps: string[];
  warning: string | null;
  disclaimer: string;
}

export async function predictDiagnosis({ input, photos, includeClinical, imageModel }: { input: DiagnosisInput; photos: DiagnosisPhoto[]; includeClinical: boolean; imageModel?: string }): Promise<DiagnosisResult> {
  const form = new FormData();
  photos.forEach((photo) => form.append("images", photo.file));
  // không chọn thì ai dùng model mặc định
  if (imageModel) form.append("model", imageModel);
  const [clinical, images] = await Promise.allSettled([
    includeClinical ? api.post<{ data: DiagnosisResult }>("/doctor/diagnosis/predict", input, { timeout: 180000 }) : Promise.resolve(null),
    photos.length ? api.post<{ data: NonNullable<DiagnosisResult["imagePredictions"]> }>("/doctor/diagnosis/classify-images", form, { timeout: 120000, headers: { "Content-Type": undefined } }) : Promise.resolve(null),
  ]);
  const result: DiagnosisResult = clinical.status === "fulfilled" && clinical.value ? clinical.value.data.data
    : { candidates: [], steps: [], warning: null, disclaimer: "Kết quả là gợi ý hỗ trợ, không phải chẩn đoán y khoa." };
  const errors = [clinical, images].filter((r) => r.status === "rejected").map((r) => {
    const error = (r as PromiseRejectedResult).reason;
    return isAxiosError(error) && typeof error.response?.data?.detail === "string" ? error.response.data.detail : "Chưa chạy được một phần dự đoán, vui lòng thử lại.";
  });
  if (clinical.status === "rejected" && (!photos.length || images.status === "rejected")) throw clinical.reason;
  if (images.status === "rejected" && !includeClinical) throw images.reason;
  if (images.status === "fulfilled" && images.value) {
    const imagePredictions = images.value.data.data;
    result.imagePredictions = imagePredictions;
    result.steps.push("cnn_predict");
    result.candidates = result.candidates.map((candidate) => ({ ...candidate, cnn: findCnnScore(candidate, imagePredictions) }));
  }
  result.warning = [result.warning, ...errors].filter(Boolean).join(" ") || null;
  return result;
}

export async function generateDiagnosisReport(form: DiagnosisInput, diseaseId: string, doctorInstructions = ""): Promise<GeneratedDiagnosisReport> {
  const response = await api.post<{ data: GeneratedDiagnosisReport }>("/doctor/diagnosis/report", { form, disease_id: diseaseId, doctor_instructions: doctorInstructions.trim() }, { timeout: 180000 });
  return response.data.data;
}

// nhãn CNN thường là nhóm bệnh: khớp khi mã bệnh hoặc bệnh cha của ứng viên nằm trong nhóm của nhãn; lấy điểm cao nhất qua các ảnh
function findCnnScore(candidate: DiagnosisCandidate, predictions: NonNullable<DiagnosisResult["imagePredictions"]>): DiagnosisCandidate["cnn"] {
  const ids = new Set(candidate.graph_ids ?? []);
  let best: DiagnosisCandidate["cnn"] = null;
  predictions.forEach((prediction, image) => {
    for (const item of prediction.top) {
      const matches = item.disease_ids?.some((id) => ids.has(id));
      if (matches && (!best || item.confidence > best.confidence)) best = { label: item.disease, confidence: item.confidence, image };
    }
  });
  return best;
}
