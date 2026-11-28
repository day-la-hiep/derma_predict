import type { PatientJourneyGraph } from "./types";

export function getMockPatientJourneyGraph(patientId: string): PatientJourneyGraph {
  return {
    patientId,
    nodes: [
      { id: patientId, label: "Patient", name: "Bệnh nhân", properties: {} },
      { id: "pres-1", label: "PtPresentation", name: "Biểu hiện 1", properties: { scope: "skin" } },
      { id: "Lesion:vesicle", label: "Lesion", name: "mụn nước", properties: {} },
      { id: "BodySite:hand", label: "BodySite", name: "bàn tay", properties: {} },
    ],
    edges: [
      { id: "group", source: patientId, target: "pres-1", type: "HAS_PRESENTATION", properties: {} },
      { id: "lesion", source: "pres-1", target: "Lesion:vesicle", type: "LESION",
        properties: { text: "mụn nước", polarity: "present", status: "current", sources: ["chat:ai:msg-1:2026-11-21T09:00:00Z"] } },
      { id: "site", source: "pres-1", target: "BodySite:hand", type: "SITE",
        properties: { text: "bàn tay", polarity: "present", status: "current", sources: ["chat:ai:msg-1:2026-11-21T09:00:00Z"] } },
    ],
  };
}
