"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/client";

// Value của Controlled Vocabulary (knowledge_service, graph/controlled-vocabulary.json): chỉ value đã được duyệt
export interface VocabTerm {
  id: string;
  kind: string;
  name_vi: string;
  name_en: string;
  aspect?: string | null;
  definition_en?: string | null;
  definition_vi?: string | null;
  synonyms?: string[];
  parent?: string | null;
}

export interface VocabOption {
  badge?: string;
  value: string;
  label: string;
  hint?: string;
  search?: string;
}

// ô nhập → loại value (và aspect với Descriptor); ô không có ở đây là lựa chọn giao diện, không phải thuật ngữ y khoa
export const VOCAB_FIELDS = {
  lesionTypes: { kind: "Lesion" },
  colors: { kind: "Descriptor", aspect: "màu" },
  surfaces: { kind: "Descriptor", aspect: "bề mặt" },
  palpation: { kind: "Descriptor" },
  shapes: { kind: "Descriptor", aspect: "hình dạng" },
  borders: { kind: "Descriptor", aspect: "bờ" },
  distribution: { kind: "Descriptor", aspect: "phân bố" },
  sites: { kind: "BodySite" },
  symptoms: { kind: "Symptom" },
  systemic: { kind: "SystemicFinding" },
  signs: { kind: "ClinicalSign" },
  diseases: { kind: "Disease" },
  allergens: { kind: "Allergen" },
  drugs: { kind: "Drug" },
  exposures: { kind: "Exposure" },
  tests: { kind: "Test" },
  testFindings: { kind: "TestFinding" },
} as const satisfies Record<string, { kind: string; aspect?: string }>;

export type VocabField = keyof typeof VOCAB_FIELDS;

async function fetchTerms(): Promise<VocabTerm[]> {
  const [terms, diseases] = await Promise.all([
    api.get<{ data: VocabTerm[] }>("/vocabulary/terms"),
    api.get<{ data: VocabTerm[] }>("/vocabulary/terms", { params: { kind: "Disease" } }),
  ]);
  return [...terms.data.data, ...diseases.data.data];
}

export function useVocabulary() {
  const query = useQuery({ queryKey: ["vocabulary", "terms"], queryFn: fetchTerms, staleTime: 5 * 60_000 });
  const terms = query.data ?? [];
  const byId = new Map(terms.map((t) => [t.id, t]));
  const options = (field: VocabField): VocabOption[] => {
    const spec: { kind: string; aspect?: string } = VOCAB_FIELDS[field];
    return terms
      .filter((t) => t.kind === spec.kind && (!spec.aspect || t.aspect === spec.aspect) && (field !== "palpation" || ["mật độ", "độ sâu", "khác"].includes(t.aspect ?? "")))
      .map((t) => ({ value: t.id, label: t.name_vi, search: [t.name_en, ...(t.synonyms ?? [])].join(" "), hint: t.definition_vi || undefined }))
      .sort((a, b) => a.label.localeCompare(b.label, "vi"));
  };
  // ID không còn trong bộ chuẩn vẫn hiện để người nhập thấy và bỏ đi
  const label = (id: string) => byId.get(id)?.name_vi ?? id;
  // đường dẫn vùng theo `parent` của BodySite, từ cấp đầu tới vùng đang xét
  const sitePath = (id: string): string[] => {
    const path: string[] = [];
    for (let current: string | undefined = id; current && byId.has(current) && !path.includes(current); current = byId.get(current)?.parent ?? undefined) path.unshift(current);
    return path;
  };
  return { options, label, sitePath, isLoading: query.isLoading, error: query.error };
}
