"use client";

import { AlertTriangle, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

/** Shown when a page crashes while rendering. `digest` lets support find the server log. */
export function ErrorPanel({ error, reset, homeHref = "/dashboard" }: { error: Error & { digest?: string }; reset: () => void; homeHref?: string }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <div className="mx-auto flex max-w-lg flex-col items-center py-20 text-center" role="alert" data-testid="error-panel">
      <span className="mb-5 inline-flex h-12 w-12 items-center justify-center rounded-xl border border-danger/30 bg-danger/10 text-danger">
        <AlertTriangle className="h-5 w-5" />
      </span>
      <h1 className="text-2xl font-semibold">Something went wrong on this page</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        The rest of the app still works. Try again, and if it keeps happening, share the reference below with your admin.
      </p>
      {error.digest && <code className="kbd mt-4 text-xs">ref {error.digest}</code>}
      <div className="mt-6 flex gap-3">
        <button type="button" onClick={reset} className="btn-primary">
          <RotateCcw className="h-4 w-4" /> Try again
        </button>
        <Link href={homeHref} className="btn-secondary">
          Go to overview
        </Link>
      </div>
    </div>
  );
}
