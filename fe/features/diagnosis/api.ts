import { isAxiosError } from "axios";
import { api } from "@/services/client";
import type { DiagnosisCandidate, DiagnosisInput, DiagnosisPhoto, DiagnosisSource, GeneratedDiagnosisReport } from "./types";

export interface DiagnosisResult {
  candidates: DiagnosisCandidate[];
  sources?: DiagnosisSource[];
  imagePredictions?: { name: string; top: CnnLabel[]; scores?: CnnLabel[]; warning: string | null }[];
  // xếp hạng chỉ theo điểm tri thức (graph), dài hơn danh sách cuối
  graph_ranking?: { disease_id: string; name: string; score: number }[];
  steps: string[];
  warning: string | null;
  disclaimer: string;
}

interface CnnLabel { disease: string; name?: string; confidence: number; disease_ids?: string[] }

export async function predictDiagnosis({ input, photos, includeClinical, imageModel }: { input: DiagnosisInput; photos: DiagnosisPhoto[]; includeClinical: boolean; imageModel?: string }): Promise<DiagnosisResult> {
  const form = new FormData();
  photos.forEach((photo) => form.append("images", photo.file));
  // không chọn thì ai dùng model mặc định
  if (imageModel) form.append("model", imageModel);
  // chạy CNN trước để backend gộp điểm ảnh vào xếp hạng; CNN lỗi thì vẫn dự đoán bằng graph
  const [images] = await Promise.allSettled([
    photos.length ? api.post<{ data: NonNullable<DiagnosisResult["imagePredictions"]> }>("/doctor/diagnosis/classify-images", form, { timeout: 120000, headers: { "Content-Type": undefined } }) : Promise.resolve(null),
  ]);
  const cnnScores = images.status === "fulfilled" && images.value ? mergeCnnScores(images.value.data.data) : [];
  const [clinical] = await Promise.allSettled([
    includeClinical ? api.post<{ data: DiagnosisResult }>("/doctor/diagnosis/predict", { ...input, cnn_scores: cnnScores }, { timeout: 180000 }) : Promise.resolve(null),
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
  }
  result.warning = [result.warning, ...errors].filter(Boolean).join(" ") || null;
  return result;
}

export async function generateDiagnosisReport(form: DiagnosisInput, diseaseId: string, doctorInstructions = ""): Promise<GeneratedDiagnosisReport> {
  const response = await api.post<{ data: GeneratedDiagnosisReport }>("/doctor/diagnosis/report", { form, disease_id: diseaseId, doctor_instructions: doctorInstructions.trim() }, { timeout: 180000 });
  return response.data.data;
}

// softmax mọi lớp, lấy cao nhất qua các ảnh; backend cần đủ lớp vì số lớp là K trong ln(p·K)
function mergeCnnScores(predictions: NonNullable<DiagnosisResult["imagePredictions"]>) {
  const best = new Map<string, { disease: string; confidence: number; disease_ids: string[] }>();
  predictions.forEach((prediction) => (prediction.scores ?? []).forEach((item) => {
    const prior = best.get(item.disease);
    if (!prior || item.confidence > prior.confidence) best.set(item.disease, { disease: item.disease, confidence: item.confidence, disease_ids: item.disease_ids ?? [] });
  }));
  return [...best.values()];
}
