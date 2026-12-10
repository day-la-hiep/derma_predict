"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import type { FinalizeInput } from "@/features/doctor";
import type { DiagnosisInput } from "@/features/diagnosis";
import type { ExamReportOutput } from "./types";
import { appointmentApi, errorMessage } from "./api";

export const qk = {
  doctors: ["appointments", "doctors"] as const,
  slots: (date: string) => ["appointments", "slots", date] as const,
  reception: (start: string, end?: string) => ["appointments", "reception", start, end ?? ""] as const,
  mine: ["appointments", "mine"] as const,
  doctorList: ["appointments", "doctor"] as const,
  detail: (id: string) => ["appointments", "detail", id] as const,
  draft: (encounterId: string) => ["appointments", "draft", encounterId] as const,
  clinicalNotes: (encounterId: string) => ["appointments", "clinical-notes", encounterId] as const,
};

function useRefresh() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["appointments"] });
}

export function useDoctors() {
  return useQuery({ queryKey: qk.doctors, queryFn: appointmentApi.listDoctors, staleTime: 5 * 60_000 });
}

export function useSlots(date: string) {
  return useQuery({ queryKey: qk.slots(date), queryFn: () => appointmentApi.listSlots(date), enabled: !!date });
}

/** `start`: đầu ngày (ISO); làm mới mỗi 30 giây vì chưa có thông báo realtime khi có lịch mới / bác sĩ bắt đầu khám */
export function useReceptionAppointments(start: string, end?: string, enabled = true) {
  return useQuery({ queryKey: qk.reception(start, end), queryFn: () => appointmentApi.listReception(start, end), refetchInterval: 30_000, enabled });
}

export function useReceptionAction() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (id: string) => appointmentApi.checkIn(id),
    onSuccess: () => {
      toast.success("Đã check-in");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useMyAppointments() {
  return useQuery({ queryKey: qk.mine, queryFn: appointmentApi.listMine });
}

export function useBookAppointment() {
  const refresh = useRefresh();
  return useMutation({
    // ảnh gửi sau khi đặt lịch thành công; ảnh lỗi không huỷ lịch đã giữ suất
    mutationFn: async ({ photos, ...body }: Parameters<typeof appointmentApi.book>[0] & { photos: File[] }) => {
      const booked = await appointmentApi.book(body);
      let failed = 0;
      for (const photo of photos) {
        try {
          await appointmentApi.addAppointmentImage(booked.id, photo);
        } catch (e) {
          console.warn("Không gửi được ảnh đặt lịch", photo.name, e);
          failed += 1;
        }
      }
      return { booked, failed };
    },
    onSuccess: ({ failed }) => {
      toast.success("Đã gửi yêu cầu đặt lịch");
      if (failed) toast.error(`${failed} ảnh chưa gửi được. Bạn có thể mang ảnh đến buổi khám.`);
      refresh();
    },
    onError: (e) => {
      toast.error(errorMessage(e));
      refresh(); // ca có thể vừa bị người khác đặt: tải lại để đánh dấu
    },
  });
}

export function useCancelMyAppointment() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) => appointmentApi.cancelMine(id, reason),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useDoctorAppointments() {
  return useQuery({ queryKey: qk.doctorList, queryFn: appointmentApi.listDoctor });
}

export function useDoctorAppointment(id: string | null) {
  return useQuery({ queryKey: qk.detail(id ?? ""), queryFn: () => appointmentApi.detail(id!), enabled: !!id });
}

type Act =
  | { kind: "start" | "revert-start" }
  | { kind: "cancel"; reason: string };

export function useAppointmentAction(id: string) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (a: Act) =>
      a.kind === "cancel"
        ? appointmentApi.cancelDoctor(id, a.reason)
        : appointmentApi.action(id, a.kind),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useEncounterDraft(encounterId: string | null) {
  return useQuery({
    queryKey: qk.draft(encounterId ?? ""),
    queryFn: () => appointmentApi.encounterDraft(encounterId!),
    enabled: !!encounterId,
    staleTime: 0,
    gcTime: 0,
  });
}

export function useClinicalNotes(encounterId: string | null) {
  return useQuery({ queryKey: qk.clinicalNotes(encounterId ?? ""), queryFn: () => appointmentApi.clinicalNotes(encounterId!), enabled: !!encounterId, staleTime: 0, gcTime: 0 });
}

export function useSaveClinicalNotes(encounterId: string) {
  return useMutation({
    mutationFn: ({ input, output }: { input: DiagnosisInput; output: ExamReportOutput }) => appointmentApi.saveClinicalNotes(encounterId, input, output),
    onError: (e) => toast.error(errorMessage(e)),
  });
}

export function useFinalizeEncounter(encounterId: string) {
  const qc = useQueryClient();
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (v: { body: FinalizeInput; diagnosisCode: string }) =>
      appointmentApi.finalizeEncounter(encounterId, v.body, v.diagnosisCode),
    onSuccess: () => {
      refresh();
      qc.invalidateQueries({ queryKey: ["doctor"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}
