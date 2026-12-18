"use client";

import { AlertTriangle, ArrowLeft, FileUp, Info, ShieldCheck, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, errMsg } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { CATEGORY_LABELS, RECORD_CATEGORIES } from "@/lib/format";
import { Alert, Button, Card, Field, Input, PageHeader, Select } from "@/components/ui";

interface UploadResult {
  id: string;
  title: string;
  processing_status: string;
  processing_message: string | null;
}

export default function UploadRecordPage() {
  const router = useRouter();
  const { members } = useFamily();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState("");
  const [title, setTitle] = useState("");
  const [docDate, setDocDate] = useState("");
  const [family, setFamily] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const [ocr, setOcr] = useState<{ tesseract_available?: boolean; pdf_text_supported?: boolean; note?: string } | null>(null);

  useEffect(() => {
    api<{ ocr: { tesseract_available?: boolean; pdf_text_supported?: boolean; note?: string } }>("/api/auth/config")
      .then((c) => setOcr(c.ocr))
      .catch(() => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Please choose a PDF or image file first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (category) fd.append("category", category);
      if (title.trim()) fd.append("title", title.trim());
      if (docDate) fd.append("document_date", docDate);
      if (family) fd.append("family_profile_id", family);
      const res = await api<UploadResult>("/api/patient/records/upload", { method: "POST", body: fd });
      setResult(res);
      router.push(`/patient/records/${res.id}`);
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-3">
        <Link href="/patient/records" className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to records
        </Link>
      </div>
      <PageHeader
        title="Upload a medical document"
        subtitle="Prescriptions, laboratory reports, radiology reports, discharge summaries or certificates. PDFs with a text layer work best."
      />

      <Alert tone="info" className="mb-5">
        <div className="flex gap-2">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <strong>Your document is never treated as verified automatically.</strong> MediFact extracts text and proposes structured
            fields, but you review and confirm every value on the next screen before anything is saved as medical information.
            Original files are stored privately and can be deleted by you at any time.
          </div>
        </div>
      </Alert>

      {ocr && !ocr.tesseract_available && (
        <Alert tone="warn" className="mb-5">
          <div className="flex gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              Image OCR is currently unavailable on this server (Tesseract is not installed), so photos/scanned pages without a text
              layer will be saved as <strong>awaiting manual entry</strong>. PDFs with a real text layer are still extracted
              automatically. You can always enter details manually after uploading.
            </div>
          </div>
        </Alert>
      )}

      {error && (
        <Alert tone="error" className="mb-4">
          {error}
        </Alert>
      )}

      <form onSubmit={submit}>
        <Card>
          <div className="space-y-4">
            <Field label="Document file (PDF, JPG or PNG, up to 15 MB)" required>
              <div
                className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/70 px-4 py-7 text-center transition hover:border-teal-500 hover:bg-teal-50/40"
                onClick={() => fileRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const f = e.dataTransfer.files?.[0];
                  if (f) setFile(f);
                }}
              >
                <FileUp className="mb-2 h-7 w-7 text-teal-600" />
                {file ? (
                  <>
                    <p className="text-sm font-medium text-navy-900">{file.name}</p>
                    <p className="mt-0.5 text-xs text-slate-500">{(file.size / 1024).toFixed(0)} KB · click to change</p>
                  </>
                ) : (
                  <>
                    <p className="text-sm font-medium text-navy-900">Click to choose a file or drag &amp; drop here</p>
                    <p className="mt-0.5 text-xs text-slate-500">PDF · JPG · JPEG · PNG</p>
                  </>
                )}
                <input
                  ref={fileRef}
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                  className="hidden"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              </div>
            </Field>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Document category" hint="Leave on Auto-detect to let MediFact classify it (you can change it before verifying).">
                <Select value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="">Auto-detect</option>
                  {RECORD_CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {CATEGORY_LABELS[c]}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Title" hint="Optional — defaults to the filename or detected category.">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Prescription — Dr. Ayesha Khan, May 2026" />
              </Field>
              <Field label="Document date" hint="Optional — may be detected from the document.">
                <Input type="date" value={docDate} onChange={(e) => setDocDate(e.target.value)} />
              </Field>
              {members.length > 0 && (
                <Field label="Whose record is this?">
                  <Select value={family} onChange={(e) => setFamily(e.target.value)}>
                    <option value="">My own record</option>
                    {members.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.full_name} ({m.relation})
                      </option>
                    ))}
                  </Select>
                </Field>
              )}
            </div>

            <div className="rounded-lg bg-slate-50 px-3.5 py-3 text-xs leading-relaxed text-slate-600">
              <Info className="mr-1 inline h-3.5 w-3.5 text-navy-700" />
              What happens next: text is extracted (PDF text layer, or OCR when available) → fields are proposed by the deterministic
              parser or optional Groq model → you review, correct and verify on the record page. If no readable text is found, the record
              is kept and you can enter the details manually.
            </div>
          </div>
        </Card>

        <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
          <Link href="/patient/records" className="btn-base border border-slate-300 bg-white px-4 py-2 text-navy-900 hover:bg-slate-50">
            Cancel
          </Link>
          <Button type="submit" variant="teal" size="md" loading={busy} disabled={!file}>
            <Upload className="h-4 w-4" /> {busy ? "Uploading & analysing…" : "Upload document"}
          </Button>
        </div>
      </form>
    </div>
  );
}
