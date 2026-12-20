"use client";

import { AlertTriangle, Bot, MessageSquarePlus, Send, ShieldCheck, Sparkles, Trash2, User } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiDelete, apiGet, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { fmtDateTime } from "@/lib/format";
import { Alert, Button, Card, PageHeader, Select, Spinner, Textarea } from "@/components/ui";

interface Source {
  id?: string;
  ref?: string;
  source_type: string;
  source_id?: string | null;
  record_id?: string | null;
  label: string;
  date?: string | null;
}

interface Msg {
  id: string;
  sender: string;
  content: string;
  language: string | null;
  mode: string | null;
  safety_flags: string[] | null;
  disclaimer: string | null;
  created_at: string | null;
  sources: Source[];
}

interface ConversationSummary {
  id: string;
  title: string | null;
  message_count: number;
  created_at: string | null;
  updated_at: string | null;
}

interface AgentTraceEntry {
  agent: string;
  status: string;
  mode?: string | null;
  detail?: string | null;
  duration_ms?: number | null;
}

interface AssistantResponse {
  conversation_id: string;
  user_message: Msg;
  message: Msg;
  mode: string;
  mode_note?: string | null;
  safety_outcome?: string | null;
  agent_trace?: AgentTraceEntry[];
  retrieved_chunks?: number | null;
  retrieval_intent?: string | null;
  memory_used?: number;
  is_emergency: boolean;
}

interface AiConfig {
  ai_mode?: string;
  mock_llm_enabled?: boolean;
  groq_enabled?: boolean;
  gemini_enabled?: boolean;
}

const SUGGESTIONS = [
  "What medications am I currently taking?",
  "Summarise my latest lab report.",
  "When was my last consultation and what did the doctor advise?",
  "Do I have any recorded allergies?",
];

export default function AssistantPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [language, setLanguage] = useState<"en" | "ur">("en");

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [loadingConv, setLoadingConv] = useState(false);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aiConfig, setAiConfig] = useState<AiConfig | null>(null);
  const [lastMeta, setLastMeta] = useState<{
    mode: string;
    mode_note?: string | null;
    safety_outcome?: string | null;
    agent_trace?: AgentTraceEntry[];
    retrieved_chunks?: number | null;
    retrieval_intent?: string | null;
    memory_used?: number;
    is_emergency: boolean;
  } | null>(null);

  const endRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    try {
      const data = await apiGet<{ items: ConversationSummary[] }>("/api/ai/conversations");
      setConversations(data.items);
    } catch {
      /* non-blocking */
    }
  }, []);

  useEffect(() => {
    loadConversations();
    apiGet<AiConfig>("/api/auth/config").then(setAiConfig).catch(() => undefined);
  }, [loadConversations]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function openConversation(id: string) {
    setConvId(id);
    setLoadingConv(true);
    setError(null);
    try {
      const data = await apiGet<{ messages: Msg[] }>(`/api/ai/conversations/${id}`);
      setMessages(data.messages);
    } catch (e) {
      setError(errMsg(e));
      setMessages([]);
    } finally {
      setLoadingConv(false);
    }
  }

  function newConversation() {
    setConvId(null);
    setMessages([]);
    setError(null);
  }

  async function removeConversation(id: string) {
    if (!window.confirm("Delete this conversation and its messages?")) return;
    try {
      await apiDelete(`/api/ai/conversations/${id}`);
      if (convId === id) newConversation();
      await loadConversations();
    } catch (e) {
      setError(errMsg(e));
    }
  }

  async function ask(text?: string) {
    const q = (text ?? question).trim();
    if (!q || asking) return;
    setError(null);
    setAsking(true);
    try {
      const res = await apiPost<AssistantResponse>("/api/ai/assistant", {
        question: q,
        conversation_id: convId || undefined,
        language,
        family_profile_id: family || undefined,
      });
      setMessages((m) => [...m, res.user_message, res.message]);
      setLastMeta({
        mode: res.mode,
        mode_note: res.mode_note,
        safety_outcome: res.safety_outcome,
        agent_trace: res.agent_trace,
        retrieved_chunks: res.retrieved_chunks,
        retrieval_intent: res.retrieval_intent,
        memory_used: res.memory_used,
        is_emergency: res.is_emergency,
      });
      setQuestion("");
      if (!convId) {
        setConvId(res.conversation_id);
        loadConversations();
      }
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setAsking(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Health assistant"
        subtitle="Ask questions about your own verified records. Answers are built only from data in your MediFact account, with the sources listed. This is not a diagnosis or a substitute for a doctor."
        actions={
          <Button variant="secondary" onClick={newConversation}>
            <MessageSquarePlus className="h-4 w-4" /> New conversation
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
        <label className="inline-flex items-center gap-2 text-xs text-slate-600">
          <span className="font-medium">Answer language</span>
          <Select value={language} onChange={(e) => setLanguage(e.target.value as "en" | "ur")} className="w-36">
            <option value="en">English</option>
            <option value="ur">Urdu</option>
          </Select>
        </label>
        {aiConfig?.mock_llm_enabled && (
          <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-800">
            MockLLM development mode — labelled demo responses
          </span>
        )}
        {aiConfig && !aiConfig.mock_llm_enabled && !aiConfig.groq_enabled && !aiConfig.gemini_enabled && (
          <span className="inline-flex items-center gap-1 tap-target rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600">
            Deterministic local retrieval mode (no AI provider configured)
          </span>
        )}
        {aiConfig?.gemini_enabled && <span className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-1 text-[11px] font-medium text-teal-800">Gemini failover available</span>}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-4">
        <div className="order-2 min-w-0 space-y-4 lg:order-1 lg:col-span-1">
          <Card title="Conversations" padded={false}>
            {conversations.length === 0 ? (
              <p className="px-4 py-6 text-xs text-slate-500">No conversations yet. Ask your first question to start one.</p>
            ) : (
              <ul className="max-h-56 divide-y divide-slate-100 overflow-y-auto overscroll-contain scrollbar-thin sm:max-h-80">
                {conversations.map((c) => (
                  <li key={c.id} className={`flex items-start gap-1 px-3 py-2 ${convId === c.id ? "bg-teal-50/60" : ""}`}>
                    <button onClick={() => openConversation(c.id)} className="min-h-[44px] min-w-0 flex-1 text-left">
                      <p className="truncate text-xs font-medium text-navy-900">{c.title || "Conversation"}</p>
                      <p className="mt-0.5 text-[10px] text-slate-500">
                        {fmtDateTime(c.updated_at || c.created_at)} · {c.message_count} message(s)
                      </p>
                    </button>
                    <button
                      onClick={() => removeConversation(c.id)}
                      className="tap-target justify-center rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-rose-600"
                      title="Delete conversation"
                      aria-label="Delete conversation"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {lastMeta && (
            <Card title="Last response trace" subtitle="Retrieval, safety and agent execution metadata.">
              <div className="space-y-2 text-xs">
                <div className="flex flex-wrap gap-1.5">
                  <span className="rounded-full bg-navy-50 px-2 py-0.5 text-[11px] font-medium text-navy-800 ring-1 ring-inset ring-navy-200">
                    Mode: {lastMeta.mode}
                  </span>
                  <span className="rounded-full bg-teal-50 px-2 py-0.5 text-[11px] font-medium text-teal-800 ring-1 ring-inset ring-teal-200">
                    Safety: {lastMeta.safety_outcome || "—"}
                  </span>
                  {lastMeta.retrieval_intent && (
                    <span className="rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 ring-1 ring-inset ring-violet-200">
                      Intent: {lastMeta.retrieval_intent}
                    </span>
                  )}
                </div>
                <p className="text-[11px] leading-relaxed text-slate-500">{lastMeta.mode_note}</p>
                <p className="text-[11px] text-slate-500">
                  Chunks searched: {lastMeta.retrieved_chunks ?? "—"} · Memory turns used: {Math.floor((lastMeta.memory_used || 0) / 2)}
                </p>
                {lastMeta.agent_trace && lastMeta.agent_trace.length > 0 && (
                  <ul className="space-y-1.5 border-t border-slate-100 pt-2">
                    {lastMeta.agent_trace.map((t, i) => (
                      <li key={`${t.agent}-${i}`} className="flex items-start justify-between gap-2">
                        <span className="min-w-0">
                          <span className="font-medium text-navy-900">{t.agent}</span>
                          <span className="block text-[10px] leading-relaxed text-slate-500">{t.detail}</span>
                        </span>
                        <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                          {t.status}{t.duration_ms != null ? ` · ${t.duration_ms}ms` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Card>
          )}
        </div>

        <div className="order-1 min-w-0 lg:order-2 lg:col-span-3">
          <Card padded={false} className="flex min-h-[440px] flex-col sm:min-h-[520px]">
            <div className="flex-1 space-y-4 overflow-y-auto overscroll-contain p-3.5 max-h-[58vh] sm:max-h-[62vh] sm:p-6">
              {loadingConv ? (
                <Spinner label="Loading conversation…" />
              ) : messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center py-4 text-center sm:py-8">
                  <span className="mb-2 rounded-xl bg-teal-50 p-3 text-teal-700">
                    <Sparkles className="h-7 w-7" />
                  </span>
                  <p className="text-sm font-semibold text-navy-900">Ask about your own medical records</p>
                  <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-500">
                    MediFact searches the records, prescriptions, lab reports and profile information saved in your account and answers
                    with citations. If nothing relevant is on file, it says so instead of guessing.
                  </p>
                  <div className="mt-4 flex flex-wrap justify-center gap-2">
                    {SUGGESTIONS.map((s) => (
                      <button
                        key={s}
                        onClick={() => ask(s)}
                        disabled={asking}
                        className="tap-target rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 transition hover:border-teal-300 hover:bg-teal-50 disabled:opacity-50"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m) => {
                  const isUser = m.sender === "user";
                  const emergency = (m.safety_flags || []).includes("emergency_escalation");
                  return (
                    <div key={m.id} className={`flex gap-2.5 ${isUser ? "justify-end" : "justify-start"}`}>
                      {!isUser && (
                        <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${emergency ? "bg-rose-100 text-rose-700" : "bg-teal-100 text-teal-700"}`}>
                          {emergency ? <AlertTriangle className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
                        </span>
                      )}
                      <div className={`max-w-[90%] rounded-xl px-3 py-2.5 text-sm sm:max-w-[85%] sm:px-3.5 ${isUser ? "bg-navy-900 text-white" : emergency ? "border border-rose-200 bg-rose-50 text-rose-900" : "border border-slate-200 bg-slate-50 text-navy-900"}`}>
                        {isUser ? (
                          <p className="whitespace-pre-wrap">{m.content}</p>
                        ) : (
                          <>
                            <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                              {m.mode && (
                                <span className="rounded-full bg-white/80 px-2 py-0.5 text-[10px] font-medium text-slate-600 ring-1 ring-inset ring-slate-200">
                                  {m.mode}
                                </span>
                              )}
                              {m.mode === "mockllm" && (
                                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-800">
                                  MockLLM demo
                                </span>
                              )}
                              {emergency && (
                                <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                                  Emergency guidance — call 1122
                                </span>
                              )}
                            </div>
                            <div className="prose-answer whitespace-pre-wrap leading-relaxed">{m.content}</div>
                            {m.sources && m.sources.length > 0 && (
                              <div className="mt-2.5 border-t border-slate-200 pt-2">
                                <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">Sources</p>
                                <div className="flex flex-wrap gap-1.5">
                                  {m.sources.map((s, idx) => {
                                    const label = `${s.label}${s.date ? ` (${s.date})` : ""}`;
                                    return s.record_id ? (
                                      <Link
                                        key={`${s.id || idx}`}
                                        href={`/patient/records/${s.record_id}`}
                                        className="max-w-full break-words rounded-full border border-teal-200 bg-white px-2 py-0.5 text-[10px] text-teal-800 hover:bg-teal-50"
                                      >
                                        {label}
                                      </Link>
                                    ) : (
                                      <span key={`${s.id || idx}`} className="max-w-full break-words tap-target rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] text-slate-600">
                                        {label}
                                      </span>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                            {m.disclaimer && (
                              <p className="mt-1.5 text-[10px] leading-relaxed text-slate-500">{m.disclaimer}</p>
                            )}
                          </>
                        )}
                      </div>
                      {isUser && (
                        <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-navy-100 text-navy-700">
                          <User className="h-4 w-4" />
                        </span>
                      )}
                    </div>
                  );
                })
              )}
              {asking && (
                <div className="flex items-center gap-2 text-xs text-slate-500">
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-teal-100 text-teal-700">
                    <Bot className="h-4 w-4" />
                  </span>
                  Searching your records and preparing an answer…
                </div>
              )}
              <div ref={endRef} />
            </div>

            <div className="border-t border-slate-100 p-3 sm:p-4">
              {error && <Alert tone="error" className="mb-2">{error}</Alert>}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  ask();
                }}
                className="flex min-w-0 items-end gap-2"
              >
                <Textarea
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      ask();
                    }
                  }}
                  placeholder={language === "ur" ? "اپنے ریکارڈ کے بارے میں سوال لکھیں…" : "Ask about your records… (Enter to send, Shift+Enter for a new line)"}
                  className="min-h-[52px] min-w-0 flex-1"
                  rows={2}
                  maxLength={2000}
                />
                <Button variant="teal" type="submit" loading={asking} disabled={!question.trim()} className="shrink-0">
                  <Send className="h-4 w-4" /> Ask
                </Button>
              </form>
              <p className="mt-2 flex items-center gap-1 text-[10px] text-slate-500">
                <ShieldCheck className="h-3 w-3" /> Only your own (or your family profile&apos;s) records are searched. Answers are
                information, not medical advice. For emergencies call 1122.
              </p>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
