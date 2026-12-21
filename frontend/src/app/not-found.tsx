import { ArrowLeft, Compass } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/ui/logo";

export default function NotFound() {
  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden px-6 text-center">
      <div aria-hidden className="glow-backdrop pointer-events-none absolute inset-x-0 top-0 h-[420px]" />
      <div aria-hidden className="bg-grid mask-fade-b pointer-events-none absolute inset-0 opacity-50" />
      <div className="relative">
        <div className="mb-10 flex justify-center">
          <Link href="/">
            <Logo />
          </Link>
        </div>
        <div className="mb-4 flex justify-center">
          <span className="eyebrow">Error 404</span>
        </div>
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">
          This page <em className="accent-word">doesn&apos;t exist.</em>
        </h1>
        <p className="mx-auto mt-4 max-w-md text-muted-foreground">
          The link may be old, or the page was moved. Check the address, or head back to somewhere familiar.
        </p>
        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <Link href="/dashboard" className="btn-primary">
            <Compass className="h-4 w-4" /> Go to dashboard
          </Link>
          <Link href="/" className="btn-secondary">
            <ArrowLeft className="h-4 w-4" /> Back to home
          </Link>
        </div>
      </div>
    </main>
  );
}
