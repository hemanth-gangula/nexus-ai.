"use client";

import { ErrorPanel } from "@/components/error-panel";

export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="min-h-screen px-6">
      <ErrorPanel error={error} reset={reset} homeHref="/" />
    </main>
  );
}
