import { isAxiosError } from "axios";
import { api } from "@/services/client";
import type { DiagnosisCandidate, DiagnosisInput, DiagnosisPhoto, DiagnosisSource, MedicalRecord, GeneratedDiagnosisReport } from "./types";

export interface DiagnosisResult {
  candidates: DiagnosisCandidate[];
  record?: MedicalRecord | null;
  sources?: DiagnosisSource[];
  imagePredictions?: { name: string; top: { disease: string; confidence: number }[]; warning: string | null }[];
  steps: string[];
  warning: string | null;
  disclaimer: string;
}

export async function suggestDiagnosis({ input, photos, includeClinical, predictOnly = false }: { input: DiagnosisInput; photos: DiagnosisPhoto[]; includeClinical: boolean; predictOnly?: boolean }): Promise<DiagnosisResult> {
  const form = new FormData();
  photos.forEach((photo) => form.append("images", photo.file));
  const [clinical, images] = await Promise.allSettled([
    includeClinical ? api.post<{ data: DiagnosisResult }>(predictOnly ? "/doctor/diagnosis/predict" : "/doctor/diagnosis/suggest", input, { timeout: 180000 }) : Promise.resolve(null),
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
    result.imagePredictions = images.value.data.data;
    result.steps.push("cnn_predict");
  }
  result.warning = [result.warning, ...errors].filter(Boolean).join(" ") || null;
  return result;
}

export async function generateDiagnosisReport(form: DiagnosisInput, diseaseId: string): Promise<GeneratedDiagnosisReport> {
  const response = await api.post<{ data: GeneratedDiagnosisReport }>("/doctor/diagnosis/report", { form, disease_id: diseaseId }, { timeout: 180000 });
  return response.data.data;
}
