import assert from "node:assert/strict";
import test from "node:test";
import { splitReportCitations } from "./reportCitations.ts";

test("separates grouped citations from report text and deduplicates links", () => {
  assert.deepEqual(splitReportCitations("- Căn cứ [E1, E2].\n- Hạn chế [E2]."), {
    text: "- Căn cứ.\n- Hạn chế.", ids: ["E1", "E2"],
  });
});

test("retains clinical brackets and does not collapse report lines", () => {
  assert.deepEqual(splitReportCitations("- BSA [5–10%].\n- Dấu hiệu (Auspitz)."), {
    text: "- BSA [5–10%].\n- Dấu hiệu (Auspitz).", ids: [],
  });
});
