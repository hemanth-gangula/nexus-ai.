"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { EvalScheduleOut, EvalSuite } from "@/types/ai_observability";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
type Repeat = "off" | "daily" | "weekly" | "monthly";

function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

const pad = (n: number) => String(n).padStart(2, "0");

/**
 * "Run automatically" for one test set. Admins are notified when a scheduled
 * run passes fewer questions than the run before it, or fails.
 */
export function EvalSchedule({ organizationId, suite, label }: { organizationId: string | null; suite: EvalSuite; label: string }) {
  const queryClient = useQueryClient();
  const params = { params: { organization_id: organizationId } };
  const key = ["ai-eval-schedules", organizationId];

  const schedules = useQuery({
    queryKey: key,
    queryFn: async () => (await apiClient.get<EvalScheduleOut[]>("/ai-observability/eval-schedules", params)).data,
    enabled: !!organizationId,
  });
  const current = schedules.data?.find((s) => s.suite === suite);

  const [repeat, setRepeat] = useState<Repeat>("off");
  const [weekday, setWeekday] = useState(0);
  const [dayOfMonth, setDayOfMonth] = useState(1);
  const [time, setTime] = useState("02:00");
  const [timezone, setTimezone] = useState(browserTimeZone);

  // Show the saved schedule for this test set.
  useEffect(() => {
    if (!schedules.data) return;
    if (!current || !current.is_active) {
      setRepeat("off");
      if (current) setTime(`${pad(current.hour)}:${pad(current.minute)}`);
      return;
    }
    setRepeat(current.frequency);
    setWeekday(current.weekday ?? 0);
    setDayOfMonth(current.day_of_month ?? 1);
    setTime(`${pad(current.hour)}:${pad(current.minute)}`);
    setTimezone(current.timezone);
  }, [schedules.data, current]);

  const save = useMutation({
    mutationFn: async () => {
      if (repeat === "off") {
        if (current) await apiClient.delete(`/ai-observability/eval-schedules/${suite}`, params);
        return null;
      }
      const [hour, minute] = time.split(":").map(Number);
      return (
        await apiClient.put<EvalScheduleOut>(
          `/ai-observability/eval-schedules/${suite}`,
          {
            frequency: repeat,
            hour,
            minute,
            weekday: repeat === "weekly" ? weekday : null,
            day_of_month: repeat === "monthly" ? dayOfMonth : null,
            timezone,
            is_active: true,
          },
          params
        )
      ).data;
    },
    onSuccess: (s) => {
      toast.success(s ? `${label} will run ${s.description.charAt(0).toLowerCase()}${s.description.slice(1)}` : `${label} won't run automatically`);
      queryClient.invalidateQueries({ queryKey: key });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const savedRepeat: Repeat = current?.is_active ? current.frequency : "off";
  const changed =
    repeat !== savedRepeat ||
    (repeat !== "off" &&
      (time !== `${pad(current?.hour ?? -1)}:${pad(current?.minute ?? -1)}` ||
        (repeat === "weekly" && weekday !== current?.weekday) ||
        (repeat === "monthly" && dayOfMonth !== current?.day_of_month)));

  return (
    <div className="mt-3 flex flex-col gap-1.5 text-xs" data-testid="eval-schedule">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">Run automatically</span>
        <select
          className="input h-8 w-auto py-0 text-xs"
          aria-label="Run automatically"
          data-testid="eval-schedule-repeat"
          value={repeat}
          onChange={(e) => setRepeat(e.target.value as Repeat)}
        >
          <option value="off">Off</option>
          <option value="daily">Every day</option>
          <option value="weekly">Every week</option>
          <option value="monthly">Every month</option>
        </select>
        {repeat === "weekly" && (
          <select
            className="input h-8 w-auto py-0 text-xs"
            aria-label="Day of the week"
            value={weekday}
            onChange={(e) => setWeekday(Number(e.target.value))}
          >
            {WEEKDAYS.map((d, i) => (
              <option key={d} value={i}>
                on {d}
              </option>
            ))}
          </select>
        )}
        {repeat === "monthly" && (
          <select
            className="input h-8 w-auto py-0 text-xs"
            aria-label="Day of the month"
            value={dayOfMonth}
            onChange={(e) => setDayOfMonth(Number(e.target.value))}
          >
            {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => (
              <option key={d} value={d}>
                on day {d}
              </option>
            ))}
          </select>
        )}
        {repeat !== "off" && (
          <>
            <span className="text-muted-foreground">at</span>
            <input
              type="time"
              className="input h-8 w-auto py-0 text-xs"
              aria-label="Time"
              data-testid="eval-schedule-time"
              value={time}
              onChange={(e) => setTime(e.target.value || "02:00")}
            />
            <span className="text-muted-foreground">({timezone})</span>
          </>
        )}
        {changed && (
          <button
            type="button"
            className="btn-secondary btn-sm"
            data-testid="eval-schedule-save"
            disabled={save.isPending}
            onClick={() => save.mutate()}
          >
            {save.isPending ? "Saving…" : "Save"}
          </button>
        )}
      </div>
      {current?.is_active && (
        <p className="text-muted-foreground" data-testid="eval-schedule-status">
          Next run {new Date(current.next_run_at).toLocaleString()}.
          {current.last_run_at && (
            <>
              {" "}
              Last scheduled run {new Date(current.last_run_at).toLocaleString()}:{" "}
              <span className={current.last_status === "ok" ? "" : "text-warning"}>
                {current.last_status === "ok"
                  ? "as good as before"
                  : current.last_status === "worse"
                    ? "worse than the run before"
                    : `failed${current.last_error ? ` (${current.last_error})` : ""}`}
              </span>
              .
            </>
          )}{" "}
          Admins get a notification if a run does worse than the one before, or fails. Each run uses model requests from your
          Groq quota.
        </p>
      )}
    </div>
  );
}
