"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuthStore } from "@/lib/auth-store";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/datasets", label: "Datasets" },
  { href: "/dashboard/documents", label: "Documents" },
  { href: "/dashboard/agents", label: "AI Agents" },
  { href: "/dashboard/automation", label: "Automation" },
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const hasHydrated = useAuthStore((s) => s.hasHydrated);
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);

  useEffect(() => {
    if (hasHydrated && !accessToken) {
      router.replace("/login");
    }
  }, [hasHydrated, accessToken, router]);

  if (!hasHydrated) {
    return <div className="flex min-h-screen items-center justify-center text-sm text-foreground/60">Loading…</div>;
  }

  if (!accessToken) {
    return null; // redirect effect above will navigate away
  }

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 flex-col border-r border-white/10 p-4">
        <div className="mb-8 px-2 text-lg font-semibold">NEXUS AI</div>
        <nav className="flex flex-1 flex-col gap-1">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`rounded-md px-3 py-2 text-sm ${
                pathname === item.href ? "bg-white/10" : "text-foreground/70 hover:bg-white/5"
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="border-t border-white/10 pt-4 text-xs text-foreground/60">
          <div data-testid="current-user-email">{user?.email}</div>
          <button onClick={logout} data-testid="logout" className="mt-2 underline">
            Sign out
          </button>
        </div>
      </aside>
      <main className="flex-1 p-8">{children}</main>
    </div>
  );
}
