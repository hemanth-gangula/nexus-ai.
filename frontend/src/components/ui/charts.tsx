"use client";

import { useId } from "react";

/** Area sparkline that bleeds to the card's bottom edge. */
export function Sparkline({ values, color = "rgb(var(--primary))", className = "" }: { values: number[]; color?: string; className?: string }) {
  const id = useId();
  const w = 120;
  const h = 32;
  if (values.length < 2) return null;
  const max = Math.max(...values, 1);
  const step = w / (values.length - 1);
  const points = values.map((v, i) => [i * step, h - 2 - (v / max) * (h - 6)] as const);
  const line = points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className={className} aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.35" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${line} L${w},${h} L0,${h} Z`} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export type BarSeries = { key: string; label: string; color: string; values: number[] };

/** Stacked bar chart with a light grid; labels are the x-axis ticks. */
export function BarChart({
  labels,
  series,
  height = 220,
  format = (v: number) => String(v),
}: {
  labels: string[];
  series: BarSeries[];
  height?: number;
  format?: (v: number) => string;
}) {
  const totals = labels.map((_, i) => series.reduce((s, x) => s + (x.values[i] ?? 0), 0));
  const rawMax = Math.max(...totals, 0);
  // Four equal steps of a "nice" size, never below 1 (counts are whole numbers).
  const step = Math.max(1, niceStep(rawMax / 4));
  const max = step * 4;
  const ticks = [0, 1, 2, 3, 4].map((t) => t * step);
  const labelEvery = Math.ceil(labels.length / 8);
  const n = labels.length;

  return (
    <div className="flex gap-3" style={{ height }}>
      <div className="flex flex-col-reverse justify-between pb-6 text-right font-mono text-[10px] text-muted-foreground">
        {ticks.map((t) => (
          <span key={t}>{format(t)}</span>
        ))}
      </div>
      <div className="relative flex-1">
        <div className="absolute inset-x-0 bottom-6 top-1.5 flex flex-col-reverse justify-between">
          {ticks.map((t) => (
            <div key={t} className="border-t border-dashed border-border/70" />
          ))}
        </div>
        <div className="absolute inset-x-0 bottom-6 top-1.5 flex items-end gap-[3px]">
          {labels.map((label, i) => (
            <div key={label + i} className="group relative flex h-full flex-1 flex-col justify-end">
              {totals[i] > 0 && (
                <div className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded-md border border-border bg-card px-2 py-1 text-[11px] shadow-pop group-hover:block">
                  <div className="font-medium">{label}</div>
                  {series.map((s) =>
                    s.values[i] ? (
                      <div key={s.key} className="flex items-center gap-1.5 text-muted-foreground">
                        <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.color }} />
                        {s.label}: <span className="tabular-nums text-foreground">{format(s.values[i])}</span>
                      </div>
                    ) : null,
                  )}
                </div>
              )}
              {series.map((s, si) => {
                const v = s.values[i] ?? 0;
                if (!v) return null;
                const top = series.slice(si + 1).every((x) => !(x.values[i] ?? 0));
                return (
                  <div
                    key={s.key}
                    className={`mx-auto w-full max-w-[28px] transition-opacity group-hover:opacity-90 ${top ? "rounded-t-[3px]" : ""}`}
                    style={{ height: `${(v / max) * 100}%`, background: s.color, opacity: 0.85 }}
                  />
                );
              })}
            </div>
          ))}
        </div>
        <div className="absolute inset-x-0 bottom-0 flex gap-[3px] font-mono text-[10px] text-muted-foreground">
          {labels.map((label, i) => (
            <span key={label + i} className="flex-1 truncate text-center">
              {i % labelEvery === 0 || i === n - 1 ? label : ""}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function niceStep(value: number) {
  if (value <= 0) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(value)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * exp >= value) return m * exp;
  return 10 * exp;
}

/** Ring gauge: value 0-100 (null shows an empty ring). */
export function Ring({ value, size = 96, stroke = 9, children }: { value: number | null; size?: number; stroke?: number; children?: React.ReactNode }) {
  const id = useId();
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value ?? 0));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <defs>
          <linearGradient id={id} x1="0" x2="1" y1="0" y2="1">
            <stop offset="0%" stopColor="rgb(var(--primary))" />
            <stop offset="100%" stopColor="rgb(var(--teal))" />
          </linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(var(--foreground) / 0.08)" strokeWidth={stroke} />
        {value !== null && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={`url(#${id})`}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${(pct / 100) * c} ${c}`}
            className="transition-all duration-700"
          />
        )}
      </svg>
      <div className="absolute inset-0 flex items-center justify-center">{children}</div>
    </div>
  );
}

/** Donut of parts; colours come from each part. */
export function Donut({ parts, size = 150, stroke = 16, children }: { parts: { value: number; color: string }[]; size?: number; stroke?: number; children?: React.ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const total = parts.reduce((s, p) => s + p.value, 0);
  let offset = 0;
  const gap = total > 0 && parts.filter((p) => p.value > 0).length > 1 ? 3 : 0;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(var(--foreground) / 0.08)" strokeWidth={stroke} />
        {total > 0 &&
          parts.map((p, i) => {
            if (!p.value) return null;
            const len = (p.value / total) * c;
            const el = (
              <circle
                key={i}
                cx={size / 2}
                cy={size / 2}
                r={r}
                fill="none"
                stroke={p.color}
                strokeWidth={stroke}
                strokeDasharray={`${Math.max(len - gap, 0.5)} ${c}`}
                strokeDashoffset={-offset}
              />
            );
            offset += len;
            return el;
          })}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">{children}</div>
    </div>
  );
}
