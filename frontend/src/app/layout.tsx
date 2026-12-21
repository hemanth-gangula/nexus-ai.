import type { Metadata } from "next";

import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: "NEXUS AI — Enterprise BI & AI Operations Platform",
  description: "Autonomous business intelligence and AI operations platform.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: browser extensions (e.g. one adding
    // data-nextraise-extension) inject attributes on <html>/<body> before
    // React hydrates. This only ignores attribute mismatches on these two
    // tags, one level deep - real mismatches in the app still surface.
    <html lang="en" suppressHydrationWarning>
      <body className="bg-background text-foreground antialiased" suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
