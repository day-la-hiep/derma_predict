// Chỉ bỏ nhãn nguồn của AI; giữ nguyên các ngoặc chứa nội dung bệnh án khác.
export function splitReportCitations(text: string): { text: string; ids: string[] } {
  const ids = new Set<string>();
  const clean = text.replace(/\[(E\d+(?:\s*,\s*E\d+)*)\]/g, (_, group: string) => {
    group.split(",").forEach((id) => ids.add(id.trim()));
    return "";
  }).replace(/[ \t]+([.,;:])/g, "$1").replace(/[ \t]+\n/g, "\n").replace(/ {2,}/g, " ").trim();
  return { text: clean, ids: [...ids] };
}
