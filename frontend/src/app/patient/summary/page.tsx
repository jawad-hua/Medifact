"use client";

import { Download, FileText, Languages, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { Alert, Card, Checkbox, Field, PageHeader, Select } from "@/components/ui";

const PDF_SECTIONS: { key: string; label: string; hint: string }[] = [
  { key: "profile", label: "Profile & demographics", hint: "Name, code, DOB/age, gender, blood group, city" },
  { key: "allergies", label: "Known allergies", hint: "Patient-reported or clinician-confirmed" },
  { key: "conditions", label: "Existing conditions", hint: "With source labels" },
  { key: "medications", label: "Medications & schedules", hint: "Source-labelled medication list" },
  { key: "prescriptions", label: "Prescriptions", hint: "Verified/signed prescriptions and items" },
  { key: "labs", label: "Laboratory results", hint: "Values, units, printed ranges and flags" },
  { key: "consultations", label: "Consultations", hint: "Clinician-confirmed consultation notes" },
  { key: "timeline", label: "Health timeline", hint: "Chronological history" },
  { key: "records", label: "Records index", hint: "Uploaded reports and verification status" },
];

export default function DoctorConsultationSummaryPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [language, setLanguage] = useState<"en" | "ur" | "bilingual">("en");
  const [sections, setSections] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(PDF_SECTIONS.map((s) => [s.key, true]))
  );

  const anySelected = PDF_SECTIONS.some((s) => sections[s.key]);
  const href = useMemo(() => {
    const params: Record<string, string | number | undefined> = {
      language,
      family_profile_id: family || undefined,
    };
    for (const s of PDF_SECTIONS) params[s.key] = sections[s.key] ? "true" : "false";
    return `/api/patient/summary/pdf${qs(params)}`;
  }, [sections, family, language]);

  return (
    <div>
      <PageHeader
        title="Doctor Consultation Summary"
        subtitle="Prepare a structured summary of your verified records to share with any doctor. Choose the sections and language; AI proposals and unverified extracted text are never included."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-6 lg:col-span-2">
          <Card
            title={
              <span className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-teal-600" /> Summary sections
              </span>
            }
            subtitle="Every item in the PDF is labelled as patient-reported, patient-verified or clinician-confirmed."
          >
            <div className="mb-3">
              <FamilySelect members={members} value={family} onChange={setFamily} />
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {PDF_SECTIONS.map((s) => (
                <div key={s.key} className="rounded-lg border border-slate-200 px-3 py-2.5">
                  <Checkbox
                    checked={!!sections[s.key]}
                    onChange={(v) => setSections((p) => ({ ...p, [s.key]: v }))}
                    label={
                      <span>
                        <span className="text-xs font-semibold text-navy-900">{s.label}</span>
                        <span className="block text-[11px] text-slate-500">{s.hint}</span>
                      </span>
                    }
                  />
                </div>
              ))}
            </div>
          </Card>

          <Alert tone="info">
            <div className="flex gap-2">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <strong>Medical safety:</strong> this summary is generated only from your record management data. It is not a diagnosis or
                treatment plan. Original uploaded documents remain the source of truth. AI-extracted values are included only after you
                verified them.
              </div>
            </div>
          </Alert>
        </div>

        <div className="space-y-4">
          <Card
            title={
              <span className="flex items-center gap-2">
                <Languages className="h-4 w-4 text-teal-600" /> Language & download
              </span>
            }
            subtitle="Bilingual PDFs include English plus a complete Urdu section."
          >
            <Field label="Summary language">
              <Select value={language} onChange={(e) => setLanguage(e.target.value as "en" | "ur" | "bilingual")}>
                <option value="en">English</option>
                <option value="ur">Urdu (اردو)</option>
                <option value="bilingual">Bilingual (English + Urdu)</option>
              </Select>
            </Field>
            {anySelected ? (
              <a
                href={href}
                target="_blank"
                rel="noreferrer"
                className="btn-base mt-3 w-full justify-center bg-teal-600 px-4 py-2 text-white hover:bg-teal-700"
              >
                <Download className="h-4 w-4" /> Download summary PDF
              </a>
            ) : (
              <Alert tone="warn" className="mt-3">Select at least one section to include.</Alert>
            )}
            <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
              The download is logged in your Privacy &amp; Access History. English and Urdu editions both include safety disclaimers noting
              that this is not a diagnosis or treatment plan.
            </p>
          </Card>
          <Card title="What is included">
            <ul className="space-y-2 text-xs leading-relaxed text-slate-600">
              <li>• Only patient-verified, patient-reported or clinician-confirmed information.</li>
              <li>• Source labels and dates alongside each item.</li>
              <li>• Laboratory values with the numerical reference range printed on the report.</li>
              <li>• Original documents are preserved privately and never modified by AI.</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
