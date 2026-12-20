"use client";

import { Archive, Download, FileJson, Lock, ShieldAlert, Trash2 } from "lucide-react";
import Link from "next/link";
import { Alert, Card, PageHeader } from "@/components/ui";

export default function DataExportPage() {
  return (
    <div>
      <PageHeader
        title="Data Export"
        subtitle="Your complete health data is portable. Download a machine-readable JSON copy or a ZIP archive that also includes every original uploaded document."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title={
            <span className="flex items-center gap-2">
              <FileJson className="h-4 w-4 text-teal-600" /> Structured JSON export
            </span>
          }
          subtitle="Profile, allergies, conditions, medications, prescriptions, lab results, consultations, records, activities, family profiles and access permissions."
        >
          <ul className="mb-4 space-y-2 text-xs leading-relaxed text-slate-600">
            <li>• Machine-readable JSON file for backups or importing into other tools.</li>
            <li>• Includes verification source labels for records.</li>
            <li>• Does not include internal secrets or another patient&apos;s data.</li>
          </ul>
          <a
            href="/api/patient/export"
            download
            className="btn-base w-full justify-center bg-teal-600 px-4 py-2 text-white hover:bg-teal-700"
          >
            <Download className="h-4 w-4" /> Download JSON export
          </a>
        </Card>

        <Card
          title={
            <span className="flex items-center gap-2">
              <Archive className="h-4 w-4 text-teal-600" /> Complete archive (JSON + original files)
            </span>
          }
          subtitle="Everything in the JSON export plus the original uploaded PDF/JPG/PNG files you preserved in your records."
        >
          <ul className="mb-4 space-y-2 text-xs leading-relaxed text-slate-600">
            <li>• <strong>medifact-data-export.json</strong> — complete structured data.</li>
            <li>• <strong>files/&lt;record-code&gt;/…</strong> — original uploaded documents, byte-for-byte.</li>
            <li>• <strong>files-manifest.json</strong> — list mapping files to records with SHA-256 hashes.</li>
          </ul>
          <a
            href="/api/patient/export/archive"
            download
            className="btn-base w-full justify-center bg-navy-900 px-4 py-2 text-white hover:bg-navy-800"
          >
            <Download className="h-4 w-4" /> Download complete ZIP archive
          </a>
        </Card>
      </div>

      <Alert tone="warn" className="mt-6">
        <div className="flex gap-2">
          <Lock className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            These files contain sensitive personal health information. Store them securely and do not share them with anyone you do not
            trust. Every export is recorded in your access history.
          </div>
        </div>
      </Alert>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Privacy & access history" subtitle="See who accessed your records and download your audit log details.">
          <Link href="/patient/doctor-access" className="btn-base w-full justify-center border border-slate-300 bg-white px-4 py-2 text-navy-900 hover:bg-slate-50">
            Open Privacy &amp; Access History
          </Link>
        </Card>
        <Card
          title={
            <span className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-rose-600" /> Account deletion
            </span>
          }
          subtitle="Permanently remove your account, records, files and grants."
        >
          <p className="mb-3 text-xs leading-relaxed text-slate-600">
            Account deletion is irreversible and requires typing a confirmation phrase. You can review the process in Profile &amp; Security.
          </p>
          <Link href="/patient/settings" className="btn-base w-full justify-center border border-rose-200 bg-rose-50 px-4 py-2 text-rose-700 hover:bg-rose-100">
            <Trash2 className="h-4 w-4" /> Go to Profile &amp; Security
          </Link>
        </Card>
      </div>
    </div>
  );
}
