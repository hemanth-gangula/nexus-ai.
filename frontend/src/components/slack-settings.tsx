"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";

export type SlackSettings = {
  connected: boolean;
  webhook_hint: string | null;
  channel_label: string | null;
  connected_at: string | null;
  problem: string | null;
  rules_with_slack: number;
};

type SlackTest = { ok: boolean; error: string | null };

/** Whether the organization has Slack connected (analysts and up can read it). */
export function useSlackSettings(organizationId: string | null, enabled = true) {
  return useQuery({
    queryKey: ["slack-settings", organizationId],
    queryFn: async () => (await apiClient.get<SlackSettings>(`/organizations/${organizationId}/slack`)).data,
    enabled: !!organizationId && enabled,
  });
}

export function slackChannelName(s: SlackSettings | undefined) {
  return s?.channel_label ? `#${s.channel_label}` : "Slack";
}

/** Connect, test and disconnect the organization's Slack channel. Admins edit; analysts only see the status. */
export function SlackSettingsCard({ organizationId, canManage }: { organizationId: string; canManage: boolean }) {
  const queryClient = useQueryClient();
  const url = `/organizations/${organizationId}/slack`;
  const settings = useSlackSettings(organizationId);
  const [editing, setEditing] = useState(false);
  const [webhook, setWebhook] = useState("");
  const [channel, setChannel] = useState("");

  const done = (data: SlackSettings | null) => {
    queryClient.setQueryData(["slack-settings", organizationId], data ?? undefined);
    queryClient.invalidateQueries({ queryKey: ["slack-settings", organizationId] });
    setEditing(false);
    setWebhook("");
  };

  const connect = useMutation({
    mutationFn: async () =>
      (await apiClient.put<SlackSettings>(url, { webhook_url: webhook.trim(), channel_label: channel.trim() || null })).data,
    onSuccess: (data) => {
      done(data);
      toast.success(`Slack connected${data.channel_label ? ` to #${data.channel_label}` : ""}. Send a test message to check it.`);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const test = useMutation({
    mutationFn: async () => (await apiClient.post<SlackTest>(`${url}/test`)).data,
    onSuccess: (r) => (r.ok ? toast.success("Test message posted to Slack") : toast.error(r.error ?? "Slack didn't accept the message")),
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const disconnect = useMutation({
    mutationFn: async () => apiClient.delete(url),
    onSuccess: () => {
      done(null);
      toast.success("Slack disconnected");
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const s = settings.data;
  const showForm = canManage && (editing || (s && !s.connected));

  return (
    <section className="card card-pad flex flex-col gap-3" data-testid="slack-settings">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Slack</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            Post alerts to a Slack channel. Turn it on for each rule below.
          </p>
        </div>
        {s?.connected && canManage && !editing && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary btn-sm" data-testid="slack-test" disabled={test.isPending} onClick={() => test.mutate()}>
              {test.isPending ? "Sending…" : "Send test message"}
            </button>
            <button type="button" className="btn-secondary btn-sm" onClick={() => { setEditing(true); setChannel(s.channel_label ?? ""); }}>
              Change
            </button>
            <button
              type="button"
              className="btn-danger btn-sm"
              data-testid="slack-disconnect"
              disabled={disconnect.isPending}
              onClick={() => {
                if (window.confirm("Disconnect Slack? Rules stop posting until you connect it again.")) disconnect.mutate();
              }}
            >
              Disconnect
            </button>
          </div>
        )}
      </div>

      {settings.error && <p className="text-sm text-danger">{extractErrorMessage(settings.error)}</p>}
      {s?.connected && (
        <p className="text-xs text-muted-foreground" data-testid="slack-status">
          Connected to <span className="text-foreground">{slackChannelName(s)}</span>
          {s.webhook_hint && <> · {s.webhook_hint}</>} · {s.rules_with_slack === 1 ? "1 rule posts here" : `${s.rules_with_slack} rules post here`}
        </p>
      )}
      {s?.problem && <p className="text-xs text-danger">{s.problem}</p>}
      {s && !s.connected && !canManage && (
        <p className="text-xs text-muted-foreground" data-testid="slack-status">Not connected. Ask an admin to connect Slack.</p>
      )}

      {showForm && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            connect.mutate();
          }}
        >
          <ol className="list-decimal space-y-1 pl-5 text-xs text-muted-foreground">
            <li>In Slack, create an app for your workspace (api.slack.com/apps) and turn on Incoming Webhooks.</li>
            <li>Add a webhook for the channel alerts should go to, and copy its URL here.</li>
          </ol>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex min-w-[18rem] flex-1 flex-col gap-1 text-sm">
              <span>Webhook URL</span>
              <input
                className="input"
                type="password"
                autoComplete="off"
                data-testid="slack-webhook-input"
                placeholder="https://hooks.slack.com/services/…"
                value={webhook}
                onChange={(e) => setWebhook(e.target.value)}
              />
            </label>
            <label className="flex w-40 flex-col gap-1 text-sm">
              <span>Channel (optional)</span>
              <input className="input" data-testid="slack-channel-input" placeholder="#alerts" value={channel} onChange={(e) => setChannel(e.target.value)} />
            </label>
            <button type="submit" className="btn-primary" data-testid="slack-connect" disabled={!webhook.trim() || connect.isPending}>
              {connect.isPending ? "Saving…" : "Connect"}
            </button>
            {editing && (
              <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>
                Cancel
              </button>
            )}
          </div>
          <p className="text-xs text-muted-foreground">The URL is stored encrypted and never shown again; anyone with it can post to the channel.</p>
        </form>
      )}
    </section>
  );
}
