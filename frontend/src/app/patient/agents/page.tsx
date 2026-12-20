"use client";

import { Bot, Clock, RefreshCw, ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Spinner, StatCard } from "@/components/ui";

interface AgentRunItem {
  id: string;
  agent?: string;
  agent_name: string;
  status: string;
  mode: string | null;
  duration_ms: number | null;
  detail: string | null;
  summary: string | null;
  created_at: string | null;
}

interface AgentInfo {
  name: string;
  role: string;
}

interface RunsResponse {
  items: AgentRunItem[];
  agents: AgentInfo[];
  ai: {
    ai_mode: string;
    configured_mode: string;
    mock_llm_enabled: boolean;
    groq_enabled: boolean;
    gemini_enabled: boolean;
    provider_chain: string[];
    failover: string;
    models: Record<string, Record<string, string>>;
  };
}

export default function AgentActivityPage() {
  const [data, setData] = useState<RunsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiGet<RunsResponse>(`/api/ai/agents/runs${qs({ limit: 100, agent: filter || undefined })}`);
      setData(res);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    load();
  }, [load]);

  const runs = data?.items || [];
  const avgDuration = runs.length
    ? Math.round(runs.reduce((sum, r) => sum + (r.duration_ms || 0), 0) / runs.length)
    : 0;
  const blocked = runs.filter((r) => r.status === "blocked").length;
  const fallback = runs.filter((r) => r.status === "fallback").length;

  return (
    <div>
      <PageHeader
        title="AI Agent Activity"
        subtitle="Execution trace for the AI agents used in your account: agent name, run time, duration, status and a non-sensitive summary. No patient medical content is stored in logs."
        actions={
          <Button variant="secondary" onClick={load} loading={loading}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
        }
      />

      <ErrorNote message={error} onRetry={load} />

      {loading && !data ? (
        <Spinner label="Loading agent activity…" />
      ) : data ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Runs recorded" value={runs.length} hint="Most recent 100 runs" tone="navy" icon={<Workflow className="h-5 w-5" />} />
            <StatCard label="Average duration" value={`${avgDuration} ms`} hint="Per agent execution" tone="teal" icon={<Clock className="h-5 w-5" />} />
            <StatCard label="Safety blocks" value={blocked} hint="Unsafe outputs / escalations" tone={blocked ? "red" : "green"} icon={<ShieldCheck className="h-5 w-5" />} />
            <StatCard label="Fallbacks" value={fallback} hint="Provider unavailable fallback" tone="amber" icon={<Bot className="h-5 w-5" />} />
          </div>

          <Card
            title={
              <span className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-teal-600" /> Current AI configuration
              </span>
            }
            subtitle={data.ai.failover}
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={data.ai.ai_mode === "mockllm" ? "amber" : data.ai.ai_mode === "local_retrieval" ? "slate" : "teal"}>
                Mode: {titleCase(data.ai.ai_mode)}
              </Badge>
              <Badge tone={data.ai.groq_enabled ? "green" : "slate"}>Groq {data.ai.groq_enabled ? "configured" : "not configured"}</Badge>
              <Badge tone={data.ai.gemini_enabled ? "green" : "slate"}>Gemini {data.ai.gemini_enabled ? "configured" : "not configured"}</Badge>
              {data.ai.mock_llm_enabled && <Badge tone="amber">MockLLM development mode</Badge>}
              {data.ai.provider_chain.length > 0 && (
                <Badge tone="navy">Failover chain: {data.ai.provider_chain.join(" → ")}</Badge>
              )}
            </div>
            {data.ai.mock_llm_enabled && (
              <Alert tone="warn" className="mt-3">
                MockLLM development mode is enabled. Outputs are clearly labelled demo responses and deterministic record retrieval is
                used; no real AI model is being called.
              </Alert>
            )}
            <div className="mt-4 overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Groq model</th>
                    <th>Gemini fallback</th>
                    <th>Development</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.ai.models).map(([task, models]) => (
                    <tr key={task}>
                      <td className="font-medium capitalize">{task}</td>
                      <td className="font-mono text-[11px]">{models.groq}</td>
                      <td className="font-mono text-[11px]">{models.gemini}</td>
                      <td className="font-mono text-[11px]">{models.mock}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Agents" subtitle="Every agent logs metadata only — never patient medical content.">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {data.agents.map((a) => (
                <div key={a.name} className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                  <p className="text-sm font-semibold text-navy-900">{a.name}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-600">{a.role}</p>
                </div>
              ))}
            </div>
          </Card>

          <Card
            title="Execution trace"
            subtitle="Newest first. Summaries contain metadata only (counts, intents, modes)."
            padded={false}
            actions={
              <select
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                className="input-base w-auto min-w-[170px] py-1.5 text-xs"
                aria-label="Filter by agent"
              >
                <option value="">All agents</option>
                {data.agents.map((a) => (
                  <option key={a.name} value={a.name}>{a.name}</option>
                ))}
              </select>
            }
          >
            {runs.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={<Bot className="h-8 w-8" />}
                  title="No agent runs yet"
                  message="Upload a document or ask the health assistant a question; the execution trace will appear here."
                />
              </div>
            ) : (
              <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Agent</th>
                      <th>Status</th>
                      <th>Mode</th>
                      <th>Duration</th>
                      <th>Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    {runs.map((r) => (
                      <tr key={r.id}>
                        <td className="whitespace-nowrap text-xs text-slate-500">{fmtDateTime(r.created_at)}</td>
                        <td className="font-medium">{r.agent_name}</td>
                        <td><Badge tone={statusTone(r.status)}>{titleCase(r.status)}</Badge></td>
                        <td className="text-xs text-slate-600">{r.mode || "—"}</td>
                        <td className="whitespace-nowrap text-xs">{r.duration_ms != null ? `${r.duration_ms} ms` : "—"}</td>
                        <td className="text-xs text-slate-600">{r.summary || r.detail || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      ) : null}
    </div>
  );
}
