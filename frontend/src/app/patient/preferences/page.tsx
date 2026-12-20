"use client";

import { Globe2, Save } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPatch, errMsg } from "@/lib/api";
import { Alert, Button, Card, ErrorNote, Field, PageHeader, Select, Spinner } from "@/components/ui";

interface PreferencesResponse {
  preferred_language: string;
  preferences: Record<string, unknown>;
  available_languages: { code: string; label: string }[];
  supported: { ui_languages: string[]; pdf_languages: string[]; note: string };
}

export default function PreferencesPage() {
  const [data, setData] = useState<PreferencesResponse | null>(null);
  const [language, setLanguage] = useState("en");
  const [summaryLanguage, setSummaryLanguage] = useState("en");
  const [assistantLanguage, setAssistantLanguage] = useState("en");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiGet<PreferencesResponse>("/api/patient/preferences");
      setData(res);
      setLanguage(res.preferred_language || "en");
      const prefs = res.preferences || {};
      setSummaryLanguage(String(prefs.summary_language || "en"));
      setAssistantLanguage(String(prefs.assistant_language || res.preferred_language || "en"));
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaved(null);
    try {
      const res = await apiPatch<PreferencesResponse>("/api/patient/preferences", {
        preferred_language: language,
        preferences: { summary_language: summaryLanguage, assistant_language: assistantLanguage },
      });
      setData(res);
      setSaved("Preferences saved.");
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Spinner label="Loading preferences…" />;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Language & Preferences"
        subtitle="Choose your preferred language for summaries and the assistant. Every request can still override these defaults."
      />
      <ErrorNote message={error} onRetry={load} />

      {data && (
        <form onSubmit={save} className="space-y-6">
          <Card
            title={
              <span className="flex items-center gap-2">
                <Globe2 className="h-4 w-4 text-teal-600" /> Language preferences
              </span>
            }
            subtitle={data.supported.note}
          >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Preferred language" hint="Used as the default for generated documents and assistant suggestions.">
                <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="en">English</option>
                  <option value="ur">اردو (Urdu)</option>
                </Select>
              </Field>
              <Field label="Doctor consultation summary language" hint="You can change this each time you download a summary.">
                <Select value={summaryLanguage} onChange={(e) => setSummaryLanguage(e.target.value)}>
                  <option value="en">English</option>
                  <option value="ur">Urdu (اردو)</option>
                  <option value="bilingual">Bilingual (English + Urdu)</option>
                </Select>
              </Field>
              <Field label="Health assistant default language">
                <Select value={assistantLanguage} onChange={(e) => setAssistantLanguage(e.target.value)}>
                  <option value="en">English</option>
                  <option value="ur">Urdu</option>
                </Select>
              </Field>
            </div>
            {saved && <Alert tone="success" className="mt-4">{saved}</Alert>}
            {error && <Alert tone="error" className="mt-4">{error}</Alert>}
            <div className="mt-4 flex justify-end">
              <Button type="submit" variant="teal" loading={saving}>
                <Save className="h-4 w-4" /> Save preferences
              </Button>
            </div>
          </Card>

          <Card title="Supported languages">
            <ul className="space-y-2 text-xs leading-relaxed text-slate-600">
              <li>• <strong>Interface &amp; assistant:</strong> English and Urdu (including Roman Urdu emergency detection).</li>
              <li>• <strong>Doctor Consultation Summary PDF:</strong> English, Urdu and bilingual editions with safety disclaimers.</li>
              <li>• <strong>Laboratory explanations:</strong> cached in both English and Urdu to reduce repeated AI calls.</li>
            </ul>
          </Card>
        </form>
      )}
    </div>
  );
}
