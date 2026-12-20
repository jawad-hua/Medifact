"use client";

import { FileSearch, Search, Sparkles } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { fmtDate, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, PageHeader, Spinner } from "@/components/ui";

interface SearchResult {
  source_type: string;
  source_id: string | null;
  record_id: string | null;
  label: string;
  date: string | null;
  snippet: string;
  score: number | null;
  retrieval: string;
}

interface SearchResponse {
  query: string;
  intent: string;
  results: SearchResult[];
  sql_hits: number;
  bm25_hits: number;
  chunk_count: number;
  note: string;
}

const SUGGESTIONS = [
  "Hemoglobin",
  "Panadol",
  "allergies",
  "latest lab report",
  "active medications",
  "blood group",
];

export default function MedicalRecordsSearchPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(
    async (term: string) => {
      const query = term.trim();
      if (!query) {
        setData(null);
        setError(null);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await apiGet<SearchResponse>(
          `/api/patient/search${qs({ q: query, family_profile_id: family || undefined, limit: 20 })}`
        );
        setData(res);
      } catch (e) {
        setError(errMsg(e));
      } finally {
        setLoading(false);
      }
    },
    [family]
  );

  useEffect(() => {
    const t = setTimeout(() => {
      if (q.trim()) run(q);
    }, 350);
    return () => clearTimeout(t);
  }, [q, run]);

  return (
    <div>
      <PageHeader
        title="Medical Records Search"
        subtitle="Intent-aware search across your own prescriptions, lab reports, medicines, documents and profile. Combines structured retrieval with relevance-ranked encrypted record chunks."
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <FamilySelect members={members} value={family} onChange={(v) => { setFamily(v); if (q.trim()) run(q); }} />
      </div>

      <Card className="mb-6">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(q);
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <Input
              className="pl-9"
              placeholder="Search your records — e.g. hemoglobin, Panadol, allergy, last lab report…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Search your medical records"
            />
          </div>
          <Button variant="teal" type="submit" loading={loading}>
            <Search className="h-4 w-4" /> Search
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Try</span>
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setQ(s)}
              className="tap-target rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 transition hover:border-teal-300 hover:bg-teal-50 hover:text-teal-800"
            >
              {s}
            </button>
          ))}
        </div>
      </Card>

      <ErrorNote message={error} onRetry={() => run(q)} />

      {loading && !data ? (
        <Spinner label="Searching your records…" />
      ) : !q.trim() ? (
        <Card>
          <EmptyState
            icon={<FileSearch className="h-8 w-8" />}
            title="Search across your own health records"
            message="Type a medicine, test name, doctor, diagnosis, document title or a natural question. Only records in your account (or the selected family profile) are searched."
          />
        </Card>
      ) : data ? (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge tone="teal">
              <Sparkles className="h-3 w-3" /> Intent: {titleCase(data.intent)}
            </Badge>
            <span>{data.results.length} result(s)</span>
            <span>· {data.sql_hits} structured hit(s)</span>
            <span>· {data.bm25_hits} BM25 hit(s)</span>
            <span>· {data.chunk_count} encrypted chunk(s) indexed</span>
          </div>
          {data.results.length === 0 ? (
            <Card>
              <EmptyState
                icon={<Search className="h-8 w-8" />}
                title="No matching records found"
                message="Nothing in your records matched this query. Try a medicine name, test name or a document title already on file."
              />
            </Card>
          ) : (
            <div className="space-y-3">
              {data.results.map((r, idx) => (
                <Card key={`${r.source_type}-${r.source_id || idx}-${idx}`} className="transition hover:border-teal-200">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone="navy">{titleCase(r.source_type)}</Badge>
                        <Badge tone={r.retrieval === "bm25" ? "violet" : "teal"}>
                          {r.retrieval === "bm25" ? "BM25 relevance" : "Structured intent match"}
                        </Badge>
                        {r.score != null && <span className="text-[10px] text-slate-500">score {r.score}</span>}
                      </div>
                      <h3 className="mt-1.5 text-sm font-semibold text-navy-900">{r.label}</h3>
                      <p className="mt-1 whitespace-pre-wrap break-words text-xs leading-relaxed text-slate-600">
                        {r.snippet}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col items-end gap-1.5">
                      {r.date && <span className="text-xs text-slate-500">{fmtDate(r.date)}</span>}
                      {r.record_id && (
                        <Link href={`/patient/records/${r.record_id}`} className="tap-target text-xs font-medium text-teal-700 hover:underline">
                          Open record
                        </Link>
                      )}
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
          <p className="mt-3 text-[11px] leading-relaxed text-slate-500">{data.note}</p>
        </>
      ) : null}
    </div>
  );
}
