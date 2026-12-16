import Link from "next/link";

export default function LandingPage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 px-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">NEXUS AI</h1>
      <p className="max-w-xl text-sm text-foreground/70">
        Enterprise Autonomous Business Intelligence &amp; AI Operations Platform.
        Many modules are still under active development — see MASTER_PROGRESS.md
        in the repository root for current status.
      </p>
      <div className="flex gap-3">
        <Link href="/login" data-testid="nav-login" className="rounded-md border border-white/20 px-4 py-2 text-sm">
          Sign in
        </Link>
        <Link
          href="/register"
          data-testid="nav-register"
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background"
        >
          Create account
        </Link>
      </div>
    </main>
  );
}
