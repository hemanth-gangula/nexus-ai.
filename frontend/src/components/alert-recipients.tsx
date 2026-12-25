"use client";

import { useQuery } from "@tanstack/react-query";
import { Mail } from "lucide-react";

import { apiClient } from "@/lib/api-client";
import type { MemberOut } from "@/types/organizations";

export function useOrgMembers(organizationId: string | null) {
  return useQuery({
    queryKey: ["members", organizationId],
    queryFn: async () => (await apiClient.get<MemberOut[]>(`/organizations/${organizationId}/members`)).data,
    enabled: !!organizationId,
    staleTime: 60_000,
  });
}

/** Pick which members get an email when an alert triggers. Members only: alerts never go to outside addresses. */
export function AlertRecipientPicker({
  organizationId,
  value,
  onChange,
  disabled,
}: {
  organizationId: string | null;
  value: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
}) {
  const members = useOrgMembers(organizationId);
  const active = (members.data ?? []).filter((m) => m.is_active);

  return (
    <fieldset className="flex flex-col gap-2" data-testid="alert-recipient-picker" disabled={disabled}>
      <legend className="label mb-1.5 flex items-center gap-1.5">
        <Mail className="h-3.5 w-3.5" /> Email when it triggers
      </legend>
      {members.isLoading && <span className="text-xs text-muted-foreground">Loading members…</span>}
      <div className="flex flex-wrap gap-2">
        {active.map((m) => {
          const on = value.includes(m.user_id);
          return (
            <button
              key={m.user_id}
              type="button"
              role="checkbox"
              aria-checked={on}
              data-testid="alert-recipient-option"
              data-email={m.email}
              title={m.email}
              onClick={() => onChange(on ? value.filter((id) => id !== m.user_id) : [...value, m.user_id])}
              className={`rounded-full border px-3 py-1 text-xs transition-colors disabled:opacity-50 ${
                on ? "border-primary/50 bg-primary/10 text-foreground" : "border-border text-muted-foreground hover:text-foreground"
              }`}
            >
              {m.full_name}
            </button>
          );
        })}
      </div>
      <span className="text-xs text-muted-foreground">
        {value.length === 0
          ? "No emails — the alert still shows in the app and the notification bell."
          : `${value.length} ${value.length === 1 ? "person" : "people"} will be emailed. Only members of this organization can be chosen.`}
      </span>
    </fieldset>
  );
}

export function recipientSummary(ids: string[], members: MemberOut[] | undefined): string {
  if (ids.length === 0) return "no emails";
  const names = ids.map((id) => members?.find((m) => m.user_id === id)?.full_name).filter(Boolean) as string[];
  if (names.length === 0) return `emails ${ids.length}`;
  return names.length <= 2 ? `emails ${names.join(" and ")}` : `emails ${names[0]} and ${names.length - 1} others`;
}
