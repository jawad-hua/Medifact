"use client";

import { Bell, CheckCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errMsg } from "@/lib/api";
import type { NotificationItem } from "@/lib/types";
import { fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";

export default function NotificationsPage() {
  const router = useRouter();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: NotificationItem[]; unread: number }>("/api/patient/notifications?limit=100");
      setItems(data.items);
      setUnread(data.unread);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function markRead(n: NotificationItem) {
    try {
      if (!n.read_at) await apiPost(`/api/patient/notifications/${n.id}/read`);
      await load();
      if (n.link) router.push(n.link);
    } catch (e) {
      setError(errMsg(e));
    }
  }

  async function markAll() {
    setBusy(true);
    try {
      await apiPost("/api/patient/notifications/read-all");
      await load();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Notifications"
        subtitle="Medication review alerts, record verification updates, appointment and access notifications."
        actions={
          <Button variant="secondary" onClick={markAll} loading={busy} disabled={unread === 0}>
            <CheckCheck className="h-4 w-4" /> Mark all read
          </Button>
        }
      />
      <ErrorNote message={error} onRetry={load} />

      {loading ? (
        <Spinner label="Loading notifications…" />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Bell className="h-8 w-8" />}
            title="No notifications yet"
            message="You will see notifications here when records are verified, appointments are scheduled or access is granted."
          />
        </Card>
      ) : (
        <div className="space-y-2">
          {items.map((n) => (
            <button
              key={n.id}
              onClick={() => markRead(n)}
              className={`block w-full rounded-xl border px-4 py-3.5 text-left transition hover:border-teal-200 hover:bg-teal-50/30 ${
                n.read_at ? "border-slate-200 bg-white" : "border-teal-200 bg-teal-50/40"
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {!n.read_at && <span className="h-2 w-2 rounded-full bg-teal-500" aria-label="Unread" />}
                    <p className="text-sm font-semibold text-navy-900">{n.title}</p>
                    {n.kind && <Badge tone={statusTone(n.kind)}>{titleCase(n.kind)}</Badge>}
                  </div>
                  {n.body && <p className="mt-1 text-xs leading-relaxed text-slate-600">{n.body}</p>}
                </div>
                <span className="shrink-0 text-[11px] text-slate-600">{fmtDateTime(n.created_at)}</span>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
