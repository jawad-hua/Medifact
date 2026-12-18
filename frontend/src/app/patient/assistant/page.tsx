"use client";

import { AlertTriangle, Bot, MessageSquarePlus, Send, ShieldCheck, Sparkles, Trash2, User } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiDelete, apiGet, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { fmtDateTime, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Select, Spinner, Textarea } from "@/components/ui";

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

interface AssistantResponse {
  conversation_id: string;
  user_message: Msg;
  message: Msg;
  mode: string;
  mode_note?: string | null;
  is_emergency: boolean;
}

interface AgentsStatus {
  mode: string;
  groq_enabled: boolean;
  note: string;
  agents: { name: string; role: string }[];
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
  const [modeNote, setModeNote] = useState<string | null>(null);

  const [status, setStatus] = useState<AgentsStatus | null>(null);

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
    apiGet<AgentsStatus>("/api/ai/agents/status")
      .then(setStatus)
      .catch(() => undefined);
  }, [loadConversations]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function openConversation(id: string) {
    setConvId(id);
    setLoadingConv(true);
    setError(null);
    setModeNote(null);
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
    setModeNote(null);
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
    setModeNote(null);
    setAsking(true);
    try {
      const res = await apiPost<AssistantResponse>("/api/ai/assistant", {
        question: q,
        conversation_id: convId || undefined,
        language,
        family_profile_id: family || undefined,
      });
      setMessages((m) => [...m, res.user_message, res.message]);
      setQuestion("");
      setModeNote(res.mode_note || null);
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
      </div>

      <div className="grid gap-5 lg:grid-cols-4">
        <div className="order-2 min-w-0 space-y-4 lg:order-1 lg:col-span-1">
          <Card title="Conversations" padded={false}>
            {conversations.length === 0 ? (
              <p className="px-4 py-5 text-xs text-slate-500">No conversations yet. Ask your first question to start one.</p>
            ) : (
              <ul className="max-h-56 divide-y divide-slate-100 overflow-y-auto overscroll-contain scrollbar-thin sm:max-h-80">
                {conversations.map((c) => (
                  <li key={c.id} className={`flex items-start gap-1 px-3 py-2 ${convId === c.id ? "bg-teal-50/60" : ""}`}>
                    <button onClick={() => openConversation(c.id)} className="min-w-0 flex-1 text-left">
                      <p className="truncate text-xs font-medium text-navy-900">{c.title || "Conversation"}</p>
                      <p className="mt-0.5 text-[10px] text-slate-400">
                        {fmtDateTime(c.updated_at || c.created_at)} · {c.message_count} message(s)
                      </p>
                    </button>
                    <button
                      onClick={() => removeConversation(c.id)}
                      className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-rose-600"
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

          {status && (
            <Card title="How answers are produced">
              <p className="text-[11px] leading-relaxed text-slate-600">{status.note}</p>
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                <Badge tone={status.groq_enabled ? "teal" : "navy"}>{status.groq_enabled ? "Groq LLM enabled" : "Local retrieval mode"}</Badge>
                <Badge tone="slate">Safety Agent active</Badge>
              </div>
              <details className="mt-2 text-[11px] text-slate-600">
                <summary className="cursor-pointer font-medium text-teal-700">Agents in this workflow</summary>
                <ul className="mt-1.5 space-y-1.5">
                  {status.agents.map((a) => (
                    <li key={a.name}>
                      <span className="font-semibold text-navy-900">{a.name}:</span> {a.role}
                    </li>
                  ))}
                </ul>
              </details>
            </Card>
          )}
        </div>

        <div className="order-1 min-w-0 lg:order-2 lg:col-span-3">
          <Card padded={false} className="flex min-h-[440px] flex-col sm:min-h-[520px]">
            <div className="flex-1 space-y-4 overflow-y-auto overscroll-contain p-3.5 max-h-[58vh] sm:max-h-[62vh] sm:p-5">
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
                        className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 transition hover:border-teal-300 hover:bg-teal-50 disabled:opacity-50"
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
                                      <span key={`${s.id || idx}`} className="max-w-full break-words rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] text-slate-600">
                                        {label}
                                      </span>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                            <div className="mt-2 flex flex-wrap items-center gap-1.5">
                              {m.mode && <Badge tone={m.mode === "safety_escalation" ? "red" : "slate"}>{titleCase(m.mode)}</Badge>}
                              {(m.safety_flags || []).map((f) => (
                                <Badge key={f} tone="amber">
                                  {titleCase(f)}
                                </Badge>
                              ))}
                            </div>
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
              {modeNote && (
                <Alert tone="info" className="mb-2">
                  {modeNote}
                </Alert>
              )}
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
              <p className="mt-2 flex items-center gap-1 text-[10px] text-slate-400">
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
