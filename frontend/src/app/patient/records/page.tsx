"use client";

import { FileText, Filter, Plus, Search, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { RecordSummary } from "@/lib/types";
import { CATEGORY_LABELS, RECORD_CATEGORIES, fmtDate, statusTone, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, Textarea } from "@/components/ui";

function RecordsInner() {
  const router = useRouter();
  const sp = useSearchParams();
  const reviewOnly = sp.get("status") === "review";
  const { members } = useFamily();

  const [family, setFamily] = useState("");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [doctor, setDoctor] = useState("");
  const [lab, setLab] = useState("");
  const [medicine, setMedicine] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<RecordSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const limit = 20;

  // manual record modal
  const [modalOpen, setModalOpen] = useState(false);
  const [mCategory, setMCategory] = useState("other");
  const [mTitle, setMTitle] = useState("");
  const [mDate, setMDate] = useState("");
  const [mNotes, setMNotes] = useState("");
  const [mBusy, setMBusy] = useState(false);
  const [mError, setMError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: RecordSummary[]; total: number }>(
        `/api/patient/records${qs({ q, category, doctor, lab, medicine, date_from: dateFrom, date_to: dateTo, family_profile_id: family, page, limit })}`
      );
      setItems(data.items);
      setTotal(data.total);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [q, category, doctor, lab, medicine, dateFrom, dateTo, family, page]);

  useEffect(() => {
    setPage(1);
  }, [q, category, doctor, lab, medicine, dateFrom, dateTo, family]);

  useEffect(() => {
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [load]);

  const shown = reviewOnly ? items.filter((r) => r.requires_review && r.processing_status !== "uploaded") : items;
  const pages = Math.max(1, Math.ceil(total / limit));

  async function submitManual(e: React.FormEvent) {
    e.preventDefault();
    setMBusy(true);
    setMError(null);
    try {
      await apiPost("/api/patient/records/manual", {
        category: mCategory,
        title: mTitle.trim(),
        document_date: mDate || undefined,
        notes: mNotes.trim() || undefined,
        family_profile_id: family || undefined,
      });
      setModalOpen(false);
      setMTitle("");
      setMDate("");
      setMNotes("");
      setMCategory("other");
      await load();
    } catch (err) {
      setMError(errMsg(err));
    } finally {
      setMBusy(false);
    }
  }

  async function deleteRecord(r: RecordSummary) {
    if (!confirm(`Delete "${r.title}"? The original file and linked patient-verified data will be removed.`)) return;
    try {
      await apiDelete(`/api/patient/records/${r.id}`);
      await load();
    } catch (e) {
      setError(errMsg(e));
    }
  }

  return (
    <div>
      <PageHeader
        title="Medical Records"
        subtitle="Prescriptions, lab reports, radiology reports and other documents in your personal health record. Only patient-verified data is treated as confirmed."
        actions={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(true)}>
              <Plus className="h-4 w-4" /> Manual entry
            </Button>
            <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
              <Upload className="h-4 w-4" /> Upload document
            </Link>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
        {reviewOnly && (
          <Badge tone="amber">
            Showing records awaiting verification
            <button onClick={() => router.replace("/patient/records")} className="ml-1 rounded hover:bg-amber-100">
              <X className="h-3 w-3" />
            </button>
          </Badge>
        )}
      </div>

      <Card className="mb-6">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <Input
              className="pl-9"
              placeholder="Search title, text, medicine, doctor, lab…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <Select aria-label="Filter by category" className="w-auto min-w-[170px]" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {RECORD_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {CATEGORY_LABELS[c]}
              </option>
            ))}
          </Select>
          <Button variant="ghost" onClick={() => setShowAdvanced((s) => !s)}>
            <Filter className="h-4 w-4" /> {showAdvanced ? "Hide filters" : "More filters"}
          </Button>
          {(q || category || doctor || lab || medicine || dateFrom || dateTo) && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setQ("");
                setCategory("");
                setDoctor("");
                setLab("");
                setMedicine("");
                setDateFrom("");
                setDateTo("");
              }}
            >
              Clear
            </Button>
          )}
        </div>
        {showAdvanced && (
          <div className="mt-3 grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 sm:grid-cols-2 lg:grid-cols-5">
            <Field label="Doctor name">
              <Input value={doctor} onChange={(e) => setDoctor(e.target.value)} placeholder="e.g. Ayesha Khan" />
            </Field>
            <Field label="Lab name">
              <Input value={lab} onChange={(e) => setLab(e.target.value)} placeholder="e.g. City Diagnostics" />
            </Field>
            <Field label="Medicine">
              <Input value={medicine} onChange={(e) => setMedicine(e.target.value)} placeholder="e.g. Panadol" />
            </Field>
            <Field label="Date from">
              <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            </Field>
          </div>
        )}
      </Card>

      <ErrorNote message={error} onRetry={load} />

      <Card padded={false}>
        {loading ? (
          <Spinner label="Loading records…" />
        ) : shown.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={<FileText className="h-8 w-8" />}
              title={reviewOnly ? "Nothing awaiting verification" : "No records found"}
              message={
                reviewOnly
                  ? "All uploaded documents have been reviewed."
                  : "Upload a prescription or lab report, or add a manual entry to get started."
              }
              action={
                <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                  <Upload className="h-3.5 w-3.5" /> Upload document
                </Link>
              }
            />
          </div>
        ) : (
          <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Category</th>
                  <th>Date</th>
                  <th>Status</th>
                  <th>Files</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id} className="transition hover:bg-slate-50/70">
                    <td>
                      <Link href={`/patient/records/${r.id}`} className="font-medium text-navy-900 hover:text-teal-700 hover:underline">
                        {r.title}
                      </Link>
                      <p className="mt-0.5 text-xs text-slate-500">{r.record_code}</p>
                    </td>
                    <td>
                      <Badge tone="navy">{CATEGORY_LABELS[r.category] || titleCase(r.category)}</Badge>
                    </td>
                    <td className="whitespace-nowrap text-slate-600">{fmtDate(r.document_date)}</td>
                    <td>
                      <Badge tone={statusTone(r.processing_status)}>{r.status_label || titleCase(r.processing_status)}</Badge>
                      {r.warning_count > 0 && <p className="mt-1 text-[11px] text-amber-700">{r.warning_count} warning(s)</p>}
                    </td>
                    <td className="text-slate-600">{r.documents.length}</td>
                    <td className="whitespace-nowrap text-right">
                      <Link href={`/patient/records/${r.id}`} className="tap-target text-xs font-medium text-teal-700 hover:underline">
                        {r.requires_review ? "Review" : "Open"}
                      </Link>
                      <button
                        onClick={() => deleteRecord(r)}
                        className="tap-target ml-3 text-xs font-medium text-rose-600 hover:underline"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {total > limit && (
        <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing {(page - 1) * limit + 1}–{Math.min(page * limit, total)} of {total}
          </span>
          <div className="flex gap-2">
            <Button variant="secondary" size="xs" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <span className="px-2 py-1">
              Page {page} of {pages}
            </span>
            <Button variant="secondary" size="xs" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </div>
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Add a manual record"
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button variant="teal" loading={mBusy} onClick={submitManual} disabled={!mTitle.trim()}>
              Save record
            </Button>
          </>
        }
      >
        <form onSubmit={submitManual} className="space-y-3.5">
          {mError && <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{mError}</p>}
          <p className="text-xs leading-relaxed text-slate-500">
            Manual entries are saved as <strong>patient-reported</strong> information (not clinically verified). For prescriptions or lab
            reports with structured data, upload the document and verify the extracted values instead.
          </p>
          <Field label="Category" required>
            <Select value={mCategory} onChange={(e) => setMCategory(e.target.value)}>
              <option value="other">Other document</option>
              <option value="medical_certificate">Medical certificate</option>
              <option value="radiology_report">Radiology report</option>
              <option value="discharge_summary">Discharge summary</option>
            </Select>
          </Field>
          <Field label="Title" required>
            <Input value={mTitle} onChange={(e) => setMTitle(e.target.value)} placeholder="e.g. Tonsillectomy discharge note" />
          </Field>
          <Field label="Document date">
            <Input type="date" value={mDate} onChange={(e) => setMDate(e.target.value)} />
          </Field>
          <Field label="Notes">
            <Textarea value={mNotes} onChange={(e) => setMNotes(e.target.value)} placeholder="What does this record say?" />
          </Field>
        </form>
      </Modal>
    </div>
  );
}

export default function PatientRecordsPage() {
  return (
    <Suspense fallback={<Spinner label="Loading records…" />}>
      <RecordsInner />
    </Suspense>
  );
}
