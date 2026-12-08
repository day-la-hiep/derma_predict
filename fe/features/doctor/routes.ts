export const doctorPaths = {
  home: "/doctor",
  queue: "/doctor/queue",
  diagnosis: "/doctor/diagnosis",
  caseDetail: (appointmentId: string) => `/doctor/cases/${encodeURIComponent(appointmentId)}`,
};
