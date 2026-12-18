import type { Allergy, Condition, LabReport, Prescription, PatientContextProfile } from "@/lib/types";

export interface ConsultNote {
  id: string;
  section: string;
  content: string;
  created_at: string | null;
  author_user_id?: string | null;
}

export interface Consult {
  id: string;
  owner_user_id: string;
  family_profile_id: string | null;
  patient_label: string;
  patient_profile_id?: string | null;
  doctor_user_id: string;
  doctor_name: string | null;
  consultation_date: string | null;
  chief_complaint: string | null;
  relevant_history: string | null;
  examination_notes: string | null;
  assessment: string | null;
  follow_up_instructions: string | null;
  follow_up_date: string | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
  notes: ConsultNote[];
  prescriptions: { id: string; prescription_code: string; status: string; version: number }[];
}

export interface DoctorPatientListItem {
  owner_user_id: string;
  family_profile_id: string | null;
  patient_label: string;
  patient_code: string | null;
  relation: string | null;
  permission_id: string;
  scope: "full_records" | "specific_records";
  granted_at: string | null;
  expires_at: string | null;
  granted_via: string;
  consultation_count: number;
  last_consultation_date: string | null;
}

export interface PatientMedication {
  id: string;
  medicine_name: string;
  strength: string | null;
  dose: string | null;
  frequency: string | null;
  duration: string | null;
  route: string | null;
  special_instructions: string | null;
  start_date: string | null;
  end_date: string | null;
  status: string;
  source: string;
  schedules: { id?: string; slot: string; time: string | null; label: string | null }[];
}

export interface PatientPrescriptionSummary {
  id: string;
  code: string;
  record_id: string | null;
  prescription_date: string | null;
  doctor_name: string | null;
  status: string;
  version: number;
  notes: string | null;
  follow_up_date: string | null;
  signed_at?: string | null;
  items: {
    id: string;
    medicine_name: string;
    strength: string | null;
    dose: string | null;
    frequency: string | null;
    duration: string | null;
    route: string | null;
    special_instructions: string | null;
  }[];
}

export interface DoctorPatientOverview {
  permission: { id: string; scope: "full_records" | "specific_records"; record_ids: string[]; expires_at: string | null; granted_at: string | null };
  profile: PatientContextProfile & { profile_type?: string };
  allergies: Allergy[];
  conditions: Condition[];
  medications: PatientMedication[];
  prescriptions: PatientPrescriptionSummary[];
  labs: LabReport[];
  consultations: {
    id: string;
    consultation_date: string | null;
    doctor_name: string | null;
    chief_complaint: string | null;
    assessment: string | null;
    examination_notes?: string | null;
    relevant_history?: string | null;
    follow_up_instructions?: string | null;
    follow_up_date?: string | null;
  }[];
  records: {
    id: string;
    record_code: string;
    category: string;
    title: string;
    document_date: string | null;
    processing_status: string;
    status_label: string;
    uploaded_at?: string | null;
    source?: string;
  }[];
  appointments: { id: string; scheduled_at: string | null; reason: string | null; status: string }[];
}

export interface DoctorInvitation {
  id: string;
  invite_code: string;
  email: string;
  patient_name: string | null;
  note: string | null;
  status: string;
  expires_at: string | null;
  responded_at?: string | null;
  created_at: string | null;
  share_instructions?: string;
}

export interface DoctorAppointment {
  id: string;
  scheduled_at: string;
  reason: string | null;
  status: string;
  owner_user_id?: string;
  family_profile_id?: string | null;
  patient_label?: string;
}

export interface DoctorBriefSource {
  ref?: string;
  source_type?: string;
  source_id?: string | null;
  record_id?: string | null;
  label: string;
  date?: string | null;
}

export interface DoctorBrief {
  content: string;
  mode: string;
  sources: DoctorBriefSource[];
  safety_flags: string[];
  disclaimer: string;
  agent_trace?: { agent?: string; status?: string; mode?: string; detail?: string }[];
  patient_label?: string;
  data_gaps?: string[];
}

export type { Prescription };
