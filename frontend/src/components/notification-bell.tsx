"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellRing, CheckCheck, UserPlus, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { apiClient } from "@/lib/api-client";
import { timeAgo } from "@/lib/overview";
import type { NotificationListOut, NotificationOut } from "@/types/notifications";

const POLL_MS = 30_000;

const KIND_ICON: Record<string, LucideIcon> = {
  "alert.triggered": BellRing,
  "member.joined": UserPlus,
};

export function NotificationBell({ organizationId }: { organizationId: string | null }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const key = ["notifications", organizationId];

  const query = useQuery({
    queryKey: key,
    queryFn: async () =>
      (await apiClient.get<NotificationListOut>("/notifications", { params: { organization_id: organizationId } })).data,
    enabled: !!organizationId,
    refetchInterval: POLL_MS,
  });

  const markRead = useMutation({
    mutationFn: async (ids: string[] | null) =>
      apiClient.post("/notifications/read", ids ? { ids } : {}, { params: { organization_id: organizationId } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
  });

  useEffect(() => {
    if (!open) return;
    function onPointer(e: MouseEvent) {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const unread = query.data?.unread ?? 0;
  const items = query.data?.items ?? [];

  function openItem(n: NotificationOut) {
    if (!n.read_at) markRead.mutate([n.id]);
    setOpen(false);
    if (n.link) router.push(n.link);
  }

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="btn-ghost relative h-9 w-9 px-0"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        aria-expanded={open}
        data-testid="notification-bell"
      >
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span
            className="absolute right-1 top-1 inline-flex min-w-[16px] items-center justify-center rounded-full bg-danger px-1 font-mono text-[9px] font-semibold leading-4 text-white"
            data-testid="notification-count"
          >
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="card absolute right-0 top-11 z-40 w-[min(360px,calc(100vw-2rem))] overflow-hidden shadow-pop animate-fade-up" data-testid="notification-panel">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <span className="text-sm font-semibold">Notifications</span>
            {unread > 0 && (
              <button
                type="button"
                onClick={() => markRead.mutate(null)}
                className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                data-testid="mark-all-read"
              >
                <CheckCheck className="h-3.5 w-3.5" /> Mark all read
              </button>
            )}
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            {items.length === 0 ? (
              <div className="px-4 py-10 text-center text-sm text-muted-foreground">
                You&apos;re all caught up. Alerts and team updates will show up here.
              </div>
            ) : (
              items.map((n) => {
                const Icon = KIND_ICON[n.kind] ?? Bell;
                return (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => openItem(n)}
                    data-testid="notification-item"
                    className={`flex w-full gap-3 border-b border-border/60 px-4 py-3 text-left last:border-0 hover:bg-accent/60 ${
                      n.read_at ? "opacity-70" : ""
                    }`}
                  >
                    <span
                      className={`mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border ${
                        n.kind === "alert.triggered" ? "border-danger/30 bg-danger/10 text-danger" : "border-primary/25 bg-primary/10 text-primary"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-start justify-between gap-2">
                        <span className="text-sm font-medium">{n.title}</span>
                        {!n.read_at && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-primary" aria-label="unread" />}
                      </span>
                      {n.body && <span className="mt-0.5 line-clamp-2 block text-xs text-muted-foreground">{n.body}</span>}
                      <span className="mt-1 block font-mono text-[10px] text-muted-foreground">{timeAgo(n.created_at)}</span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
