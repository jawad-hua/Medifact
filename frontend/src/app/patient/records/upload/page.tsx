"use client";

import { ArrowLeft, FileUp, Info, ShieldCheck, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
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
  const [duplicateMessage, setDuplicateMessage] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);

  async function submit(e: React.FormEvent | null, force = false) {
    e?.preventDefault();
    if (!file) {
      setError("Please choose a PDF or image file first.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError("File exceeds the 10 MB upload limit. Please compress the image or PDF and try again.");
      return;
    }
    setBusy(true);
    setError(null);
    setDuplicateMessage(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (category) fd.append("category", category);
      if (title.trim()) fd.append("title", title.trim());
      if (docDate) fd.append("document_date", docDate);
      if (family) fd.append("family_profile_id", family);
      if (force) fd.append("force", "true");
      const res = await api<UploadResult>("/api/patient/records/upload", { method: "POST", body: fd });
      setResult(res);
      router.push(`/patient/records/${res.id}`);
    } catch (err) {
      const status = (err as { status?: number }).status;
      if (status === 409) {
        setDuplicateMessage(errMsg(err));
      } else {
        setError(errMsg(err));
      }
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-3">
        <Link href="/patient/records" className="tap-target inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to records
        </Link>
      </div>
      <PageHeader
        title="Upload a medical document"
        subtitle="Add a prescription, laboratory report, radiology report, discharge summary or certificate. PDF, JPG or PNG."
      />

      <Alert tone="info" className="mb-6">
        <div className="flex gap-2">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <strong>Your document is never treated as verified automatically.</strong> MediFact extracts text and proposes structured
            fields, but you review and confirm every value on the next screen before anything is saved as medical information.
            Original files are stored privately and can be deleted by you at any time.
          </div>
        </div>
      </Alert>

      {error && (
        <Alert tone="error" className="mb-4">
          {error}
        </Alert>
      )}
      {duplicateMessage && (
        <Alert tone="warn" title="Possible duplicate document" className="mb-4">
          <p>{duplicateMessage}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button variant="secondary" size="xs" onClick={() => submit(null, true)} loading={busy}>
              Upload anyway (keep another copy)
            </Button>
            <Link href="/patient/records" className="btn-base border border-slate-300 bg-white px-2.5 py-1 text-xs text-navy-900 hover:bg-slate-50">
              View existing records
            </Link>
          </div>
        </Alert>
      )}

      <form onSubmit={(e) => submit(e)}>
        <Card>
          <div className="space-y-4">
            <Field label="Document file (PDF, JPG or PNG, up to 10 MB)" required>
              <input type="hidden" aria-hidden="true" />
              <div
                className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/70 px-4 py-8 text-center transition hover:border-teal-500 hover:bg-teal-50/40"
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
                    <p className="mt-0.5 text-xs text-slate-500">PDF · JPG · JPEG · PNG · max 10 MB · file content is verified</p>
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

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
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
              We will read the document and prepare the details for your review. Nothing is saved as verified until you check and confirm it.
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
