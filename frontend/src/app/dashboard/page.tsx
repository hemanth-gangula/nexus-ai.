"use client";

import { useAuthStore } from "@/lib/auth-store";

export default function DashboardOverviewPage() {
  const user = useAuthStore((s) => s.user);

  return (
    <div>
      <h1 className="mb-1 text-2xl font-semibold" data-testid="dashboard-heading">
        Welcome{user?.full_name ? `, ${user.full_name}` : ""}
      </h1>
      <p className="mb-6 text-sm text-foreground/60">
        {user?.memberships.length
          ? `You belong to ${user.memberships.length} organization${user.memberships.length > 1 ? "s" : ""}.`
          : "No organization memberships found."}
      </p>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {user?.memberships.map((m) => (
          <div key={m.organization_id} className="rounded-lg border border-white/10 p-4">
            <div className="text-sm text-foreground/60">Organization</div>
            <div className="font-medium">{m.organization_name}</div>
            <div className="mt-1 text-xs uppercase tracking-wide text-foreground/50">{m.role}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
