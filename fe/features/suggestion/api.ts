import { isAxiosError } from "axios";
import type { ApiSendMessageResult } from "@/services/apiAdapters";
import { api } from "@/services/client";

export interface SuggestionInput {
  conversation_id: string;
  message: string;
  file_keys: string[];
  age: number | null;
  sex: "" | "Nam" | "Nữ";
  sites: string[];
  lesions: string[];
  colors: string[];
  symptoms: string[];
  surfaces: string[];
  shapes: string[];
  borders: string[];
  distribution: string[];
  exposures: string[];
  states: string[];
  occupation: string;
  region: string;
  duration: string;
  duration_unit: string;
  course: string;
  treatments: string;
  response: string;
  contact: "yes" | "no" | "unknown";
  contact_who: string;
  family: string;
  description: string;
  background: string;
}


export interface PatientTerm {
  id: string;
  kind: "BodySite" | "Lesion" | "Descriptor" | "Symptom" | "Exposure";
  aspect?: string | null;
  name_vi: string;
  name_en: string;
  synonyms?: string[];
}

export async function fetchPatientTerms(): Promise<PatientTerm[]> {
  const response = await api.get<{ data: PatientTerm[] }>("/vocabulary/patient-terms");
  return response.data.data;
}

export async function requestSuggestion(input: SuggestionInput, photos: File[]): Promise<ApiSendMessageResult> {
  const form = new FormData();
  form.append("data", JSON.stringify(input));
  photos.forEach((photo) => form.append("images", photo));
  const response = await api.post<{ data: ApiSendMessageResult }>("/patient/suggestion", form, {
    timeout: 180000,
    headers: { "Content-Type": undefined },
  });
  return response.data.data;
}

export function getSuggestionError(error: unknown): string {
  if (isAxiosError(error) && typeof error.response?.data?.detail === "string") return error.response.data.detail;
  return "Chưa lấy được gợi ý, bạn vui lòng thử lại.";
}
