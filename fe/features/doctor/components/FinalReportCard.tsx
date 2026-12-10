import { cn } from "@/lib/utils";

export { formatDate } from "@/lib/utils";

export function ReferenceBadge({ className }: { className?: string }) {
  return (
    <span className={cn("shrink-0 text-xs font-medium text-brand", className)}>Tham khảo</span>
  );
}
