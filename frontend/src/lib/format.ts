export function fmtDate(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function fmtDateTime(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtTime(value?: string | null): string {
  if (!value) return "—";
  return value.slice(0, 5);
}

export function titleCase(value?: string | null): string {
  if (!value) return "—";
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

export function localDatetimeToISO(value: string): string | undefined {
  if (!value) return undefined;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return undefined;
  return d.toISOString();
}

export type Tone = "slate" | "teal" | "green" | "amber" | "red" | "navy" | "violet";

export function statusTone(status?: string | null): Tone {
  switch ((status || "").toLowerCase()) {
    case "verified":
    case "signed":
    case "manual":
    case "confirmed":
    case "accepted":
    case "completed":
    case "taken":
    case "used":
    case "normal":
    case "negative":
    case "non-reactive":
      return "green";
    case "active":
    case "clinician_confirmed":
      return "teal";
    case "needs_review":
    case "ocr_unavailable":
    case "uploaded":
    case "pending":
    case "requested":
    case "paused":
    case "draft":
    case "expired":
    case "revised":
    case "skipped":
    case "high":
    case "low":
    case "abnormal":
    case "positive":
    case "reactive":
    case "pending_review":
      return "amber";
    case "revoked":
    case "rejected":
    case "declined":
    case "cancelled":
    case "missed":
    case "failed":
      return "red";
    default:
      return "slate";
  }
}

export function flagTone(flag?: string | null): Tone {
  switch ((flag || "").toLowerCase()) {
    case "high":
    case "low":
    case "abnormal":
    case "positive":
    case "reactive":
      return "red";
    case "normal":
    case "negative":
    case "non-reactive":
      return "green";
    default:
      return "slate";
  }
}

export const MED_SLOTS = ["morning", "afternoon", "evening", "night", "custom"] as const;

export function slotTime(slot: string): string {
  switch (slot) {
    case "morning":
      return "08:00";
    case "afternoon":
      return "14:00";
    case "evening":
      return "18:00";
    case "night":
      return "21:00";
    default:
      return "12:00";
  }
}

export const CATEGORY_LABELS: Record<string, string> = {
  prescription: "Prescription",
  lab_report: "Laboratory report",
  medical_certificate: "Medical certificate",
  radiology_report: "Radiology report",
  discharge_summary: "Discharge summary",
  other: "Other document",
};

export const RECORD_CATEGORIES = [
  "prescription",
  "lab_report",
  "medical_certificate",
  "radiology_report",
  "discharge_summary",
  "other",
] as const;
