"use client";

import { useQuery } from "@tanstack/react-query";
import { doctorApi } from "./api";

export const qk = {
  myReportsAll: ["doctor", "my-reports"] as const,
  myReports: (q: string) => ["doctor", "my-reports", q] as const,
  profileReports: (profileId: string) => ["doctor", "profile-reports", profileId] as const,
};

export function useMyFinalReports(q: string) {
  return useQuery({
    queryKey: qk.myReports(q),
    queryFn: () => doctorApi.listMyFinalReports(q),
    placeholderData: (prev) => prev,
  });
}

export function useProfileFinalReports(profileId: string | null) {
  return useQuery({
    queryKey: qk.profileReports(profileId ?? ""),
    queryFn: () => doctorApi.listProfileFinalReports(profileId!),
    enabled: !!profileId,
  });
}
