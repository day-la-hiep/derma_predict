export const doctorPaths = {
  home: "/doctor",
  queue: "/doctor/queue",
  caseDetail: (appointmentId: string) => `/doctor/cases/${encodeURIComponent(appointmentId)}`,
};
