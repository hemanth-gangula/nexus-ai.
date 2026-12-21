"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { Toaster } from "sonner";

import { useTheme } from "@/lib/theme";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1 } } }));
  const [theme] = useTheme();

  return (
    <QueryClientProvider client={queryClient}>
      {children}
      <Toaster richColors closeButton theme={theme} position="top-right" />
    </QueryClientProvider>
  );
}
