// Lựa chọn viết theo lời thường cho người bệnh; `id` là nút trên đồ thị tri thức
export interface Option {
  id: string;
  label: string;
  hint?: string;
}

export const SITES: Option[] = [
  { id: "BodySite:face", label: "Mặt" },
  { id: "BodySite:scalp", label: "Da đầu" },
  { id: "BodySite:neck", label: "Cổ" },
  { id: "BodySite:trunk", label: "Lưng, bụng" },
  { id: "BodySite:chest", label: "Ngực" },
  { id: "BodySite:axilla", label: "Nách" },
  { id: "BodySite:upper_extremity", label: "Cánh tay" },
  { id: "BodySite:hand", label: "Bàn tay" },
  { id: "BodySite:lower_extremity", label: "Chân" },
  { id: "BodySite:foot", label: "Bàn chân" },
  { id: "BodySite:external_genitalia", label: "Vùng kín" },
  { id: "BodySite:oral_mucosa", label: "Trong miệng" },
];

export const LESIONS: Option[] = [
  { id: "Lesion:macule", label: "Đốm đổi màu", hint: "phẳng, không gồ lên" },
  { id: "Lesion:papule", label: "Nốt sẩn", hint: "nhỏ, gồ lên" },
  { id: "Lesion:plaque", label: "Mảng dày", hint: "rộng, nổi trên da" },
  { id: "Lesion:nodule", label: "Cục", hint: "cứng, nằm sâu" },
  { id: "Lesion:vesicle", label: "Mụn nước", hint: "nhỏ, có nước" },
  { id: "Lesion:bulla", label: "Bọng nước", hint: "to, phồng rộp" },
  { id: "Lesion:pustule", label: "Mụn mủ", hint: "đầu trắng vàng" },
  { id: "Lesion:scale", label: "Bong vảy", hint: "tróc da khô" },
  { id: "Lesion:crust", label: "Đóng mày", hint: "dịch khô lại" },
  { id: "Lesion:erosion", label: "Trợt da", hint: "mất lớp ngoài" },
  { id: "Lesion:ulcer", label: "Loét", hint: "vết sâu, lâu lành" },
  { id: "Lesion:alopecia", label: "Rụng tóc", hint: "thưa hoặc mất tóc" },
];

export const COLORS: Option[] = [
  { id: "Descriptor:red", label: "Đỏ" },
  { id: "Descriptor:pink", label: "Hồng" },
  { id: "Descriptor:white", label: "Trắng" },
  { id: "Descriptor:yellow", label: "Vàng" },
  { id: "Descriptor:brown", label: "Nâu" },
  { id: "Descriptor:black", label: "Đen" },
];

export const SYMPTOMS: Option[] = [
  { id: "Symptom:ngua", label: "Ngứa" },
  { id: "Symptom:dau", label: "Đau" },
  { id: "Symptom:bong_rat", label: "Bỏng rát" },
  { id: "Symptom:kho_da", label: "Khô da" },
  { id: "Symptom:sot", label: "Sốt" },
  { id: "Symptom:met_moi", label: "Mệt mỏi" },
];
