"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ImagePlus, Stethoscope, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ChipMulti, ChipSingle, Field, VocabTags } from "@/features/diagnosis/components/fields";
import { OPTIONS } from "@/features/diagnosis/constants";
import { useChatStore } from "@/features/chat/store";
import { useActiveProfile } from "@/features/patient-profile/hooks";
import type { PatientProfile } from "@/features/patient-profile/types";
import { fetchPatientTerms, type SuggestionInput } from "./api";
import { COLORS, LESIONS, SITES, SYMPTOMS, type Option } from "./options";

const MAX_PHOTOS = 3;
const MAX_PHOTO_BYTES = 10 * 1024 * 1024;
const FACT_LABELS = { history: "Tiền sử", allergy: "Dị ứng", medication: "Đang dùng" } as const;

// các ô chọn nhiều theo danh mục; `common` là mục hay gặp, hiện lên đầu với lời lẽ dễ hiểu
const PICKERS = [
  { field: "sites", title: "Bị ở đâu?", message: "Vị trí", kind: "BodySite", aspect: "", common: SITES },
  { field: "lesions", title: "Trông giống gì?", message: "Biểu hiện", kind: "Lesion", aspect: "", common: LESIONS },
  { field: "colors", title: "Màu gì?", message: "Màu", kind: "Descriptor", aspect: "màu", common: COLORS },
  { field: "surfaces", title: "Bề mặt thế nào?", message: "Bề mặt", kind: "Descriptor", aspect: "bề mặt", common: [] },
  { field: "shapes", title: "Hình dạng", message: "Hình dạng", kind: "Descriptor", aspect: "hình dạng", common: [] },
  { field: "borders", title: "Viền vùng da", message: "Viền", kind: "Descriptor", aspect: "bờ", common: [] },
  { field: "distribution", title: "Phân bố, sắp xếp", message: "Phân bố", kind: "Descriptor", aspect: "phân bố", common: [] },
  { field: "symptoms", title: "Bạn cảm thấy thế nào?", message: "Cảm giác, triệu chứng", kind: "Symptom", aspect: "", common: SYMPTOMS },
  { field: "exposures", title: "Gần đây có tiếp xúc gì?", message: "Đã tiếp xúc", kind: "Exposure", aspect: "", common: [] },
] as const;
const LESION_PICKERS = PICKERS.slice(0, 7);
const CONTACT = { yes: "Có", no: "Không" } as const;
const TEXTS = [
  { field: "occupation", title: "Nghề nghiệp", message: "Nghề nghiệp", placeholder: "Nông dân, văn phòng…", max: 100 },
  { field: "region", title: "Nơi sống", message: "Nơi sống", placeholder: "Tỉnh, vùng", max: 100 },
  { field: "treatments", title: "Đã bôi hoặc uống gì?", message: "Đã dùng", placeholder: "Tên thuốc, kem đã thử", max: 500 },
  { field: "response", title: "Dùng xong thấy sao?", message: "Sau khi dùng", placeholder: "Đỡ, không đỡ, nặng thêm…", max: 500 },
  { field: "family", title: "Gia đình có ai bị bệnh da?", message: "Gia đình", placeholder: "Ví dụ: bố bị vảy nến", max: 300 },
] as const;

type PickerField = (typeof PICKERS)[number]["field"];
type Choices = Record<PickerField, string[]> & {
  states: string[];
  duration: string;
  duration_unit: string;
  course: string;
  contact: "yes" | "no" | "unknown";
  contact_who: string;
  occupation: string;
  region: string;
  treatments: string;
  response: string;
  family: string;
  description: string;
};

const EMPTY: Choices = {
  sites: [], lesions: [], colors: [], surfaces: [], shapes: [], borders: [], distribution: [], symptoms: [], exposures: [],
  states: [], duration: "", duration_unit: "ngày", course: "", contact: "unknown", contact_who: "",
  occupation: "", region: "", treatments: "", response: "", family: "", description: "",
};

function getAge(dob: string): number | null {
  const birth = new Date(dob);
  if (Number.isNaN(birth.getTime())) return null;
  const today = new Date();
  const beforeBirthday =
    today.getMonth() < birth.getMonth() || (today.getMonth() === birth.getMonth() && today.getDate() < birth.getDate());
  return Math.max(0, today.getFullYear() - birth.getFullYear() - (beforeBirthday ? 1 : 0));
}

const getSex = (profile: PatientProfile): SuggestionInput["sex"] => (profile.gender === "male" ? "Nam" : "Nữ");

export function SuggestionDialog() {
  const { profiles, activeProfile, setActiveProfileId } = useActiveProfile();
  const sendSuggestion = useChatStore((state) => state.sendSuggestion);
  const busy = useChatStore((state) => (state.activeStreams[state.activeId ?? ""] ?? 0) > 0);
  const [open, setOpen] = useState(false);
  const [choices, setChoices] = useState<Choices>(EMPTY);
  const [photos, setPhotos] = useState<File[]>([]);
  const [photoError, setPhotoError] = useState("");
  const vocabulary = useQuery({ queryKey: ["vocabulary", "patient"], queryFn: fetchPatientTerms, staleTime: 5 * 60_000, enabled: open });
  const terms = vocabulary.data ?? [];
  const getOptions = (picker: (typeof PICKERS)[number]) => {
    const common: readonly Option[] = picker.common;
    const rest = terms
      .filter((term) => term.kind === picker.kind && (!picker.aspect || term.aspect === picker.aspect) && !common.some((item) => item.id === term.id))
      .sort((a, b) => a.name_vi.localeCompare(b.name_vi, "vi"));
    const known = common.map((item) => {
      const term = terms.find((t) => t.id === item.id);
      return {
        value: item.id,
        label: item.hint ? `${item.label} (${item.hint})` : item.label,
        search: [term?.name_vi, term?.name_en, ...(term?.synonyms ?? [])].join(" "),
      };
    });
    return [...known, ...rest.map((term) => ({ value: term.id, label: term.name_vi, search: [term.name_en, ...(term.synonyms ?? [])].join(" ") }))];
  };
  const getLabel = (picker: (typeof PICKERS)[number], id: string) => {
    const common: readonly Option[] = picker.common;
    return common.find((item) => item.id === id)?.label ?? terms.find((term) => term.id === id)?.name_vi ?? id;
  };

  const previews = useMemo(() => photos.map((photo) => URL.createObjectURL(photo)), [photos]);
  useEffect(() => () => previews.forEach((url) => URL.revokeObjectURL(url)), [previews]);

  const facts = activeProfile?.long_term_facts ?? [];
  const background = facts.map((fact) => `${FACT_LABELS[fact.fact_type]}: ${fact.label}`).join("; ").slice(0, 1000);
  const filled =
    photos.length > 0 || PICKERS.some((picker) => choices[picker.field].length > 0) || choices.description.trim() !== "";
  const set = (patch: Partial<Choices>) => setChoices((current) => ({ ...current, ...patch }));

  const addPhotos = (files: FileList | null) => {
    const incoming = Array.from(files ?? []);
    const valid = incoming.filter((file) => /^image\/(jpeg|png|webp)$/.test(file.type) && file.size <= MAX_PHOTO_BYTES);
    const next = [...photos, ...valid].slice(0, MAX_PHOTOS);
    setPhotoError(next.length < photos.length + incoming.length ? "Tối đa 3 ảnh JPEG, PNG hoặc WebP, mỗi ảnh 10 MB." : "");
    setPhotos(next);
  };

  const submit = () => {
    const message = [
      ...PICKERS.map((picker) => choices[picker.field].length > 0 &&
        `${picker.message}: ${choices[picker.field].map((id) => getLabel(picker, id).toLowerCase()).join(", ")}.`),
      choices.duration && `Đã bị: ${choices.duration} ${choices.duration_unit}.`,
      choices.course && `Diễn tiến: ${choices.course.toLowerCase()}.`,
      choices.states.length > 0 && `Tình trạng: ${choices.states.join(", ").toLowerCase()}.`,
      choices.contact !== "unknown" && `Người xung quanh bị giống: ${CONTACT[choices.contact].toLowerCase()} ${choices.contact_who}`.trim() + ".",
      ...TEXTS.map((text) => choices[text.field].trim() && `${text.message}: ${choices[text.field].trim()}.`),
      choices.description.trim(),
    ].filter(Boolean).join("\n");
    void sendSuggestion(
      {
        ...choices,
        message: (message || "Mình gửi ảnh vùng da cần xem.").slice(0, 1500),
        age: activeProfile ? getAge(activeProfile.dob) : null,
        sex: activeProfile ? getSex(activeProfile) : "",
        background,
      },
      photos,
    );
    setOpen(false);
    setChoices(EMPTY);
    setPhotos([]);
    setPhotoError("");
  };

  const renderPicker = (picker: (typeof PICKERS)[number]) => (
    <Field key={picker.field} label={picker.title}>
      <VocabTags options={getOptions(picker)} value={choices[picker.field]} placeholder="Gõ để tìm"
        label={(id) => getLabel(picker, id)} onChange={(ids) => set({ [picker.field]: ids })} />
    </Field>
  );

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button
          type="button"
          className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-brand/40 bg-brand/10 px-2.5 py-1.5 text-xs font-medium text-brand transition-all hover:bg-brand/20"
        >
          <Stethoscope className="size-3.5" />
          Gợi ý bệnh
        </button>
      </DialogTrigger>
      <DialogContent className="flex max-h-[90dvh] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
        <DialogHeader className="border-b border-border px-5 py-4 text-left">
          <DialogTitle>Da bạn đang thế nào?</DialogTitle>
          <DialogDescription>Chỉ là gợi ý tham khảo, không thay thế việc khám bác sĩ.</DialogDescription>
          {activeProfile && (
            <div className="flex flex-wrap items-center gap-2 pt-2 text-xs text-muted-foreground">
              <span>Cho:</span>
              {profiles.length > 1 ? (
                <select
                  value={activeProfile.id}
                  onChange={(e) => setActiveProfileId(e.target.value)}
                  aria-label="Chọn hồ sơ"
                  className="rounded-md border border-border bg-background px-2 py-1 text-foreground"
                >
                  {profiles.map((profile) => (
                    <option key={profile.id} value={profile.id}>{profile.full_name}</option>
                  ))}
                </select>
              ) : (
                <span className="font-medium text-foreground">{activeProfile.full_name}</span>
              )}
              <span>· {getSex(activeProfile)} · {getAge(activeProfile.dob)} tuổi</span>
              {facts.length > 0 && <span>· dùng cả tiền sử trong hồ sơ</span>}
            </div>
          )}
        </DialogHeader>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-foreground">Vùng da bị</h3>
            {LESION_PICKERS.map((picker) => renderPicker(picker))}
          </section>
          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-foreground">Cảm giác và diễn biến</h3>
            {renderPicker(PICKERS[7])}
            <Field label="Bị bao lâu rồi?">
              <div className="flex flex-wrap items-center gap-2">
                <Input type="number" min={0} value={choices.duration} onChange={(e) => set({ duration: e.target.value })} className="w-24" aria-label="Bị bao lâu rồi?" />
                <ChipSingle options={OPTIONS.durationUnit} value={choices.duration_unit} onChange={(v) => set({ duration_unit: v || "ngày" })} />
              </div>
            </Field>
            <Field label="Diễn tiến">
              <ChipSingle options={OPTIONS.course} value={choices.course} onChange={(course) => set({ course })} />
            </Field>
          </section>
          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-foreground">Thêm về bạn</h3>
            {renderPicker(PICKERS[8])}
            <Field label="Đang có tình trạng nào?">
              <ChipMulti options={OPTIONS.states} value={choices.states} onChange={(states) => set({ states })} />
            </Field>
            <Field label="Người xung quanh có ai bị giống không?">
              <div className="flex flex-wrap items-center gap-2">
                <ChipSingle options={[{ value: "yes", label: "Có" }, { value: "no", label: "Không" }]}
                  value={choices.contact === "unknown" ? "" : choices.contact}
                  onChange={(v) => set({ contact: v === "yes" || v === "no" ? v : "unknown" })} />
                {choices.contact === "yes" && (
                  <Input value={choices.contact_who} maxLength={200} onChange={(e) => set({ contact_who: e.target.value })}
                    placeholder="Là ai?" className="min-w-40 flex-1" aria-label="Người bị giống là ai" />
                )}
              </div>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              {TEXTS.map((text) => (
                <Field key={text.field} label={text.title}>
                  <Input value={choices[text.field]} maxLength={text.max} placeholder={text.placeholder} aria-label={text.title}
                    onChange={(e) => set({ [text.field]: e.target.value })} />
                </Field>
              ))}
            </div>
          </section>
          <label className="block space-y-2">
            <span className="text-sm font-semibold text-foreground">Kể thêm (không bắt buộc)</span>
            <Textarea
              value={choices.description}
              maxLength={500}
              onChange={(e) => setChoices((current) => ({ ...current, description: e.target.value }))}
              placeholder="Ví dụ: bị 2 tuần nay, ngứa nhiều về đêm, lan dần ra"
            />
          </label>
          <div className="space-y-2">
            <p className="text-sm font-semibold text-foreground">Ảnh vùng da (không bắt buộc)</p>
            <div className="flex flex-wrap gap-2">
              {photos.map((photo, index) => (
                <div key={previews[index]} className="relative size-20 overflow-hidden rounded-xl border border-border">
                  {/* eslint-disable-next-line @next/next/no-img-element -- ảnh tạm trong trình duyệt */}
                  <img src={previews[index]} alt={photo.name} className="size-full object-cover" />
                  <button
                    type="button"
                    aria-label={`Bỏ ảnh ${photo.name}`}
                    onClick={() => setPhotos((current) => current.filter((_, i) => i !== index))}
                    className="absolute right-1 top-1 cursor-pointer rounded-full bg-background/90 p-0.5"
                  >
                    <X className="size-3" />
                  </button>
                </div>
              ))}
              {photos.length < MAX_PHOTOS && (
                <label className="flex size-20 cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-border text-[11px] text-muted-foreground hover:border-brand/40">
                  <ImagePlus className="size-5" />
                  Thêm ảnh
                  <input
                    type="file"
                    multiple
                    hidden
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(e) => {
                      addPhotos(e.target.files);
                      e.target.value = "";
                    }}
                  />
                </label>
              )}
            </div>
            {photoError && <p role="alert" className="text-xs text-destructive">{photoError}</p>}
          </div>
        </div>

        <div className="flex justify-end border-t border-border px-5 py-3">
          <Button type="button" variant="brand" disabled={!filled || busy} onClick={submit}>
            Xem gợi ý
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
