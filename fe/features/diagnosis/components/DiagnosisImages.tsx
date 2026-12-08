"use client";

import { useEffect, useRef, useState } from "react";
import { Camera, ImagePlus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Hint } from "@/components/ui/hint";
import type { DiagnosisPhoto } from "../types";

function PhotoPreview({ file }: { file: File }) {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const next = URL.createObjectURL(file);
    if (image.current) image.current.src = next;
    return () => URL.revokeObjectURL(next);
  }, [file]);
  // Ảnh vừa chọn chỉ nằm trong bộ nhớ trình duyệt, chưa có URL qua Next Image.
  // eslint-disable-next-line @next/next/no-img-element
  return <img ref={image} alt={file.name} className="aspect-square w-full rounded-md object-cover" />;
}

export function DiagnosisImages({ photos, disabled, onChange, onCameraStateChange }: {
  photos: DiagnosisPhoto[]; disabled: boolean; onChange: (photos: DiagnosisPhoto[]) => void; onCameraStateChange: (active: boolean) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [camera, setCamera] = useState(false);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; stream.current?.getTracks().forEach((track) => track.stop()); onCameraStateChange(false); };
  }, [onCameraStateChange]);
  useEffect(() => {
    if (camera && video.current) video.current.srcObject = stream.current;
  }, [camera]);
  const stopCamera = () => {
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    setCamera(false);
    onCameraStateChange(false);
  };
  const add = (files: File[]) => {
    setError("");
    if (photos.length + files.length > 3) { setError("Tối đa 3 ảnh."); return; }
    if (files.some((file) => !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024)) {
      setError("Chọn ảnh JPEG, PNG hoặc WebP, tối đa 10 MB mỗi ảnh."); return;
    }
    onChange([...photos, ...files.map((file) => ({ id: crypto.randomUUID(), file }))]);
  };
  const openCamera = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) { setError("Camera cần HTTPS hoặc localhost. Bạn có thể chọn ảnh có sẵn."); return; }
    setOpening(true);
    onCameraStateChange(true);
    try {
      const next = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      if (!mounted.current) { next.getTracks().forEach((track) => track.stop()); return; }
      stream.current = next;
      setCamera(true);
    } catch { onCameraStateChange(false); setError("Không mở được camera. Kiểm tra quyền truy cập hoặc chọn ảnh có sẵn."); }
    finally { if (mounted.current) setOpening(false); }
  };
  const takePhoto = () => {
    if (!video.current?.videoWidth) { setError("Camera chưa sẵn sàng, hãy thử lại."); return; }
    const canvas = document.createElement("canvas");
    canvas.width = video.current.videoWidth;
    canvas.height = video.current.videoHeight;
    canvas.getContext("2d")?.drawImage(video.current, 0, 0);
    canvas.toBlob((blob) => {
      if (blob && mounted.current) { add([new File([blob], `ton-thuong-${Date.now()}.jpg`, { type: "image/jpeg" })]); stopCamera(); }
    }, "image/jpeg", 0.9);
  };
  return <section className="space-y-3 border-t border-border pt-4" aria-label="Ảnh tổn thương">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-sm font-semibold">Ảnh tổn thương <span className="text-muted-foreground">{photos.length}/3</span></h2>
      <div className="flex gap-2">
        <Hint content="Mở camera để chụp tổn thương. Cần cấp quyền camera trên HTTPS hoặc localhost.">
          <Button type="button" variant="outline" size="sm" disabled={disabled || photos.length >= 3 || opening || camera} onClick={openCamera}><Camera />{opening ? "Đang mở…" : "Chụp ảnh"}</Button>
        </Hint>
        <Hint content="Chọn tối đa 3 ảnh JPEG, PNG hoặc WebP, mỗi ảnh tối đa 10 MB. Ảnh được gửi để phân tích khi bấm Gợi ý.">
          <Button type="button" variant="outline" size="sm" disabled={disabled || photos.length >= 3 || camera} onClick={() => input.current?.click()}><ImagePlus />Chọn ảnh</Button>
        </Hint>
        <input ref={input} className="hidden" type="file" accept="image/jpeg,image/png,image/webp" multiple aria-label="Chọn ảnh tổn thương" disabled={disabled} onChange={(event) => { add(Array.from(event.target.files ?? [])); event.target.value = ""; }} />
      </div>
    </div>
    {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
    {camera && <div className="space-y-2">
      <video ref={video} autoPlay playsInline muted className="max-h-72 w-full rounded-md bg-muted" aria-label="Xem trước camera" />
      <div className="flex gap-2"><Button type="button" size="sm" variant="brand" disabled={disabled} onClick={takePhoto}>Chụp</Button><Button type="button" size="sm" variant="outline" onClick={stopCamera}>Đóng</Button></div>
    </div>}
    {photos.length > 0 && <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {photos.map((photo) => <div key={photo.id} className="min-w-0 space-y-2 rounded-md border border-border p-2">
        <PhotoPreview file={photo.file} />
        <div className="flex items-center gap-1"><span className="min-w-0 flex-1 truncate text-xs" title={photo.file.name}>{photo.file.name}</span>
          <Hint content="Bỏ ảnh khỏi lần dự đoán này."><Button type="button" variant="ghost" size="icon-xs" aria-label={`Bỏ ảnh ${photo.file.name}`} disabled={disabled} onClick={() => onChange(photos.filter((p) => p.id !== photo.id))}><X /></Button></Hint>
        </div>

      </div>)}
    </div>}
  </section>;
}
