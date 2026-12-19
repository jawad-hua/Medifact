export interface PatientProfile {
  id: string;
  patient_code: string;
  full_name: string | null;
  date_of_birth: string | null;
  age_years: number | null;
  gender: string | null;
  blood_group: string | null;
  phone: string | null;
  city: string | null;
  photo_url: string | null;
  emergency_contact_name: string | null;
  emergency_contact_phone: string | null;
  onboarding_complete: boolean;
  updated_at: string | null;
}

export interface DoctorProfile {
  id: string;
  doctor_code: string;
  full_name: string | null;
  photo_url: string | null;
  qualification: string | null;
  specialty: string | null;
  pmdc_number: string | null;
  clinic_name: string | null;
  clinic_address: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  experience_years: number | null;
  consultation_hours: string | null;
  verification_status: "pending" | "verified" | "rejected";
  verification_notes: string | null;
  onboarding_complete: boolean;
  submitted_at: string | null;
  reviewed_at: string | null;
  updated_at: string | null;
}

export interface Me {
  id: string;
  email: string;
  name: string | null;
  picture_url: string | null;
  role: "patient" | "doctor";
  onboarding_complete: boolean;
  verification_status: string | null;
  profile: PatientProfile | DoctorProfile | null;
  created_at: string | null;
}

export interface NotificationItem {
  id: string;
  title: string;
  body: string | null;
  kind: string | null;
  link: string | null;
  created_at: string | null;
  read_at: string | null;
}

export interface RecordSummary {
  id: string;
  record_code: string;
  category: string;
  category_label: string;
  title: string;
  document_date: string | null;
  uploaded_at: string | null;
  processing_status: string;
  status_label: string;
  source: string;
  family_profile_id: string | null;
  verified_at: string | null;
  ai_mode: string | null;
  requires_review: boolean;
  warning_count: number;
  documents: {
    id: string;
    filename_original: string;
    mime_type: string;
    size_bytes: number;
    page_count: number | null;
    created_at: string | null;
  }[];
}

export interface PrescriptionItem {
  id: string;
  medicine_name: string;
  strength: string | null;
  dose: string | null;
  frequency: string | null;
  duration: string | null;
  route: string | null;
  special_instructions: string | null;
  uncertain_fields?: string[];
  field_confidence?: Record<string, number> | null;
  source_text?: string | null;
  verified: boolean;
  sort_order: number;
}

export interface Prescription {
  id: string;
  prescription_code: string;
  record_id: string | null;
  owner_user_id: string;
  family_profile_id: string | null;
  doctor_user_id: string | null;
  doctor_name: string | null;
  doctor_pmdc: string | null;
  patient_name: string | null;
  patient_label?: string;
  patient_id?: string;
  prescription_date: string | null;
  status: string;
  version: number;
  parent_prescription_id: string | null;
  consultation_id: string | null;
  notes: string | null;
  follow_up_date: string | null;
  signature_name: string | null;
  signed_at: string | null;
  created_by_role: string;
  created_at: string | null;
  updated_at: string | null;
  items: PrescriptionItem[];
}

export interface LabResult {
  id: string;
  test_name: string;
  test_name_normalized: string;
  result_value: string | null;
  unit: string | null;
  reference_range: string | null;
  abnormal_flag: string | null;
  range_status?: string | null;
  uncertain?: boolean;
  source_text?: string | null;
}

export interface LabReport {
  id: string;
  record_id: string | null;
  lab_name: string | null;
  report_date: string | null;
  summary: string | null;
  results: LabResult[];
}

export interface Allergy {
  id: string;
  allergen: string;
  reaction: string | null;
  severity: string | null;
  source: string;
}

export interface Condition {
  id: string;
  name: string;
  diagnosed_date: string | null;
  status: string | null;
  source: string;
  notes: string | null;
}

export interface Schedule {
  id?: string;
  slot: string;
  time: string | null;
  label: string | null;
  active?: boolean;
}

export interface Medication {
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
  prescription_item_id: string | null;
  family_profile_id?: string | null;
  schedules: Schedule[];
  created_at?: string | null;
}

export interface TodayDose {
  schedule_id: string;
  medication_id: string;
  medicine_name: string;
  strength: string | null;
  dose: string | null;
  frequency: string | null;
  duration: string | null;
  route: string | null;
  special_instructions: string | null;
  slot: string;
  time: string | null;
  label: string | null;
  status: "pending" | "taken" | "missed" | "skipped";
  is_overdue: boolean;
  taken_at: string | null;
  note: string | null;
  source: string;
  dosage_date?: string;
  dose_date: string;
}

export interface FamilyMember {
  id: string;
  member_code: string;
  full_name: string;
  relation: string;
  date_of_birth: string | null;
  age_years: number | null;
  gender: string | null;
  blood_group: string | null;
  is_minor: boolean;
  guardian_name: string | null;
  guardian_consent: boolean;
  notes: string | null;
  created_at: string | null;
}

export interface TimelineEntry {
  key: string;
  type: string;
  category: string;
  date: string;
  title: string;
  subtitle: string;
  source: string;
  author: string;
  verification_status: string;
  verification_label: string;
  record_id: string | null;
}

export interface AccessPermission {
  id: string;
  owner_user_id: string;
  family_profile_id: string | null;
  family_member: { id: string; full_name: string; relation: string } | null;
  doctor_user_id: string;
  doctor: {
    id: string | null;
    doctor_code: string | null;
    full_name: string | null;
    specialty: string | null;
    qualification: string | null;
    clinic_name: string | null;
    pmdc_number: string | null;
    photo_url: string | null;
  };
  scope: "full_records" | "specific_records";
  record_ids: string[];
  grant_reason: string | null;
  granted_via: string;
  granted_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  status: string;
  patient_label?: string;
  patient_code?: string;
}

export interface Activity {
  id: string;
  activity_type: string;
  label: string;
  value: number | null;
  unit: string | null;
  note: string | null;
  recorded_at: string | null;
  family_profile_id: string | null;
  self_reported: boolean;
}

export interface PatientContextProfile {
  profile_id: string | null;
  profile_type: "primary" | "family";
  patient_code: string | null;
  full_name: string | null;
  relation?: string;
  date_of_birth: string | null;
  age_years: number | null;
  gender: string | null;
  blood_group: string | null;
  city: string | null;
  phone: string | null;
  is_minor?: boolean;
  guardian_name?: string | null;
  emergency_contact_name?: string | null;
  emergency_contact_phone?: string | null;
}
