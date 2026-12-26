"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Pause, Play, Trash2, Zap } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { REPORT_FORMAT_LABEL } from "@/lib/reports";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { ReportFrequency, ReportOut, ReportScheduleOut } from "@/types/reports";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/** The report settings chosen in the form above, reused for the schedule. */
export interface ReportSettings {
  format: ReportOut["format"];
  metric_column: string | null;
  groupby_column: string | null;
  date_column: string | null;
  include_forecast: boolean;
}

/**
 * Schedules for one dataset's report: "every Monday at 09:00, as PDF". Each run
 * makes a new report in the list below and a notification for whoever set it up.
 */
export function ReportSchedules({ datasetId, settings }: { datasetId: string; settings: ReportSettings }) {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const userId = useAuthStore((s) => s.user?.id);
  const membership = useActiveMembership();
  const canSchedule = roleAtLeast(membership?.role, "analyst");
  const isAdmin = roleAtLeast(membership?.role, "admin");
  const queryClient = useQueryClient();
  const params = { params: { organization_id: organizationId } };

  const [open, setOpen] = useState(false);
  const [frequency, setFrequency] = useState<ReportFrequency>("weekly");
  const [weekday, setWeekday] = useState(0);
  const [dayOfMonth, setDayOfMonth] = useState(1);
  const [time, setTime] = useState("09:00");
  const [timezone] = useState(browserTimeZone);

  const schedules = useQuery({
    queryKey: ["report-schedules", organizationId, datasetId],
    queryFn: async () =>
      (
        await apiClient.get<ReportScheduleOut[]>("/report-schedules", {
          params: { organization_id: organizationId, dataset_id: datasetId },
        })
      ).data,
    enabled: !!organizationId,
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["report-schedules", organizationId, datasetId] });
    queryClient.invalidateQueries({ queryKey: ["reports", organizationId] });
    queryClient.invalidateQueries({ queryKey: ["notifications", organizationId] });
  };

  const create = useMutation({
    mutationFn: async () => {
      const [hour, minute] = time.split(":").map(Number);
      return (
        await apiClient.post<ReportScheduleOut>(
          "/report-schedules",
          {
            dataset_id: datasetId,
            ...settings,
            frequency,
            weekday: frequency === "weekly" ? weekday : null,
            day_of_month: frequency === "monthly" ? dayOfMonth : null,
            hour,
            minute,
            timezone,
          },
          params
        )
      ).data;
    },
    onSuccess: (s) => {
      toast.success(`Scheduled: ${s.description}`);
      setOpen(false);
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const setActive = useMutation({
    mutationFn: async ({ id, active }: { id: string; active: boolean }) =>
      (await apiClient.patch<ReportScheduleOut>(`/report-schedules/${id}`, { is_active: active }, params)).data,
    onSuccess: (s) => {
      toast.success(s.is_active ? "Schedule resumed" : "Schedule paused");
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const runNow = useMutation({
    mutationFn: async (id: string) => (await apiClient.post<ReportScheduleOut>(`/report-schedules/${id}/run`, null, params)).data,
    onSuccess: (s) => {
      if (s.last_status === "ok") toast.success("Report generated. It's in the list below.");
      else toast.error(s.last_error ?? "The report could not be generated");
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const remove = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/report-schedules/${id}`, params),
    onSuccess: () => {
      toast.success("Schedule deleted. Reports it made are kept.");
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const items = schedules.data ?? [];

  return (
    <section className="flex flex-col gap-3" data-testid="report-schedules">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="eyebrow-plain text-foreground/70">Schedules</h2>
        {canSchedule && !open && (
          <button type="button" className="btn-secondary btn-sm" data-testid="schedule-report-button" onClick={() => setOpen(true)}>
            <CalendarClock className="h-3.5 w-3.5" /> Schedule this report
          </button>
        )}
      </div>

      {open && (
        <div className="card-pad flex flex-col gap-3" data-testid="schedule-form">
          <p className="text-sm text-muted-foreground">
            Makes a {REPORT_FORMAT_LABEL[settings.format]} report with the settings above, on a schedule. Each one appears in
            the list below and you get a notification.
          </p>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">Repeat</span>
              <select
                className="input"
                data-testid="schedule-frequency"
                value={frequency}
                onChange={(e) => setFrequency(e.target.value as ReportFrequency)}
              >
                <option value="daily">Every day</option>
                <option value="weekly">Every week</option>
                <option value="monthly">Every month</option>
              </select>
            </label>
            {frequency === "weekly" && (
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">On</span>
                <select className="input" data-testid="schedule-weekday" value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
                  {WEEKDAYS.map((d, i) => (
                    <option key={d} value={i}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {frequency === "monthly" && (
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">On day</span>
                <select
                  className="input"
                  data-testid="schedule-day-of-month"
                  value={dayOfMonth}
                  onChange={(e) => setDayOfMonth(Number(e.target.value))}
                >
                  {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">At</span>
              <input
                type="time"
                className="input"
                data-testid="schedule-time"
                value={time}
                onChange={(e) => setTime(e.target.value || "09:00")}
              />
            </label>
            <span className="pb-2 text-xs text-muted-foreground">Time zone: {timezone}</span>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              className="btn-primary btn-sm"
              data-testid="schedule-save"
              disabled={create.isPending}
              onClick={() => create.mutate()}
            >
              {create.isPending ? "Saving…" : "Save schedule"}
            </button>
            <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {schedules.data && items.length === 0 && !open && (
        <p className="text-sm text-muted-foreground" data-testid="schedules-empty">
          No schedules. {canSchedule ? "Schedule this report to get it every day, week or month." : "Analysts can schedule reports."}
        </p>
      )}

      {items.length > 0 && (
        <ul className="flex flex-col gap-2">
          {items.map((s) => {
            const mayChange = canSchedule && (s.created_by_user_id === userId || isAdmin);
            return (
              <li
                key={s.id}
                data-testid="schedule-row"
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card"
              >
                <div className="flex min-w-0 flex-col gap-0.5">
                  <span className="font-medium" data-testid="schedule-description">
                    {REPORT_FORMAT_LABEL[s.format]} · {s.description}
                  </span>
                  <span className="text-xs text-muted-foreground" data-testid="schedule-status">
                    {s.is_active ? `Next: ${new Date(s.next_run_at).toLocaleString()}` : "Paused"}
                    {s.last_run_at &&
                      ` · Last run ${new Date(s.last_run_at).toLocaleString()}: ${s.last_status === "ok" ? "done" : "failed"}`}
                    {s.created_by_email && ` · by ${s.created_by_email}`}
                  </span>
                  {s.last_status === "failed" && s.last_error && (
                    <span className="text-xs text-danger" data-testid="schedule-error">
                      {s.last_error}
                    </span>
                  )}
                </div>
                {mayChange && (
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="schedule-run-now"
                      disabled={runNow.isPending}
                      onClick={() => runNow.mutate(s.id)}
                      title="Make the report now; the schedule stays as it is"
                    >
                      <Zap className="h-3.5 w-3.5" /> Run now
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="schedule-toggle"
                      onClick={() => setActive.mutate({ id: s.id, active: !s.is_active })}
                    >
                      {s.is_active ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                      {s.is_active ? "Pause" : "Resume"}
                    </button>
                    <button
                      type="button"
                      className="btn-ghost btn-sm"
                      data-testid="schedule-delete"
                      aria-label="Delete schedule"
                      onClick={() => {
                        if (window.confirm(`Delete the schedule "${s.description}"? Reports it already made are kept.`)) remove.mutate(s.id);
                      }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
