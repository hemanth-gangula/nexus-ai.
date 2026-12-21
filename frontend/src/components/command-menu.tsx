"use client";

import { useQuery } from "@tanstack/react-query";
import { CornerDownLeft, Database, FileText, Search, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { apiClient } from "@/lib/api-client";
import type { DatasetOut } from "@/types/dataset";
import type { DocumentOut } from "@/types/rag";

export type CommandPage = { href: string; label: string; icon: LucideIcon; group: string };

type Item = { id: string; label: string; hint?: string; group: string; icon: LucideIcon; href: string };

/** Opens with Ctrl/Cmd+K, or with the search button the caller renders via `onOpenChange`. */
export function CommandMenu({
  open,
  onOpenChange,
  pages,
  organizationId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pages: CommandPage[];
  organizationId: string | null;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const params = { params: { organization_id: organizationId } };

  // Same query keys as the Datasets/Documents pages, so their cache is reused.
  const datasets = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", params)).data,
    enabled: open && !!organizationId,
  });
  const documents = useQuery({
    queryKey: ["rag-documents", organizationId],
    queryFn: async () => (await apiClient.get<DocumentOut[]>("/rag/documents", params)).data,
    enabled: open && !!organizationId,
  });

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const all: Item[] = [
      ...pages.map((p) => ({ id: `page:${p.href}`, label: p.label, hint: p.group, group: "Pages", icon: p.icon, href: p.href })),
      ...(datasets.data ?? []).map((d) => ({
        id: `dataset:${d.id}`,
        label: d.name,
        hint: `${d.row_count.toLocaleString()} rows`,
        group: "Datasets",
        icon: Database,
        href: `/dashboard/datasets/${d.id}/profile`,
      })),
      ...(documents.data ?? []).map((d) => ({
        id: `document:${d.id}`,
        label: d.filename,
        hint: "Document",
        group: "Documents",
        icon: FileText,
        href: "/dashboard/documents",
      })),
    ];
    const q = query.trim().toLowerCase();
    const filtered = q ? all.filter((i) => i.label.toLowerCase().includes(q) || i.group.toLowerCase().includes(q)) : all;
    return filtered.slice(0, 40);
  }, [pages, datasets.data, documents.data, query]);

  useEffect(() => setActive(0), [query]);
  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const go = useCallback(
    (item: Item | undefined) => {
      if (!item) return;
      onOpenChange(false);
      router.push(item.href);
    },
    [onOpenChange, router],
  );

  if (!open) return null;

  let lastGroup = "";
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]" role="dialog" aria-modal="true" aria-label="Search">
      <div className="absolute inset-0 bg-background/60 backdrop-blur-sm" onClick={() => onOpenChange(false)} />
      <div className="card relative w-full max-w-xl overflow-hidden shadow-pop animate-fade-up" data-testid="command-menu">
        <div className="flex items-center gap-3 border-b border-border px-4">
          <Search className="h-4 w-4 text-muted-foreground" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((a) => Math.min(a + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((a) => Math.max(a - 1, 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                go(items[active]);
              } else if (e.key === "Escape") {
                onOpenChange(false);
              }
            }}
            placeholder="Search pages, datasets and documents…"
            className="h-12 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            data-testid="command-input"
          />
          <span className="kbd">Esc</span>
        </div>
        <div ref={listRef} className="max-h-[50vh] overflow-y-auto p-2">
          {items.length === 0 ? (
            <div className="px-3 py-8 text-center text-sm text-muted-foreground">No matches for “{query}”.</div>
          ) : (
            items.map((item, index) => {
              const header = item.group !== lastGroup ? item.group : null;
              lastGroup = item.group;
              const Icon = item.icon;
              return (
                <div key={item.id}>
                  {header && <div className="px-3 pb-1 pt-2 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">{header}</div>}
                  <button
                    type="button"
                    data-index={index}
                    data-testid="command-item"
                    onMouseMove={() => setActive(index)}
                    onClick={() => go(item)}
                    className={`flex w-full items-center gap-3 rounded-md px-3 py-2 text-left text-sm ${
                      index === active ? "bg-accent text-foreground" : "text-foreground/80"
                    }`}
                  >
                    <Icon className={`h-4 w-4 shrink-0 ${index === active ? "text-primary" : "text-muted-foreground"}`} />
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    {item.hint && <span className="shrink-0 text-xs text-muted-foreground">{item.hint}</span>}
                    {index === active && <CornerDownLeft className="h-3.5 w-3.5 text-muted-foreground" />}
                  </button>
                </div>
              );
            })
          )}
        </div>
        <div className="flex items-center gap-4 border-t border-border px-4 py-2 font-mono text-[10px] text-muted-foreground">
          <span><span className="kbd">↑</span> <span className="kbd">↓</span> move</span>
          <span><span className="kbd">↵</span> open</span>
          <span className="ml-auto"><span className="kbd">Ctrl</span> <span className="kbd">K</span> toggle</span>
        </div>
      </div>
    </div>
  );
}
