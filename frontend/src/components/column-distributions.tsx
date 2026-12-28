"use client";

import { useState } from "react";

import type { ColumnDistributionOut, ColumnProfileOut } from "@/types/profiling";

// Small multiples: one chart per column, one series each, so one bar color
// (--chart-bar) and no legend. Bars are capped at 24px, 4px rounded at the
// top, 2px apart; hovering a bar (its whole column is the target) shows its
// count and share. "Show as table" lists every bar's numbers.

const PERIOD: Record<string, string> = { day: "by day", month: "by month", year: "by year", decade: "by decade" };

function fmt(value: number): string {
  return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function share(count: number, total: number): string {
  if (total === 0) return "0%";
  const pct = (100 * count) / total;
  return pct > 0 && pct < 1 ? "<1%" : `${Math.round(pct)}%`;
}


/** One line under the column's name: its range or its values, and what isn't drawn. */
function caption(col: ColumnProfileOut): string {
  const d = col.distribution;
  const parts: string[] = [];
  if (!d || d.kind === "empty") {
    parts.push("No values");
  } else if (d.kind === "mostly_unique") {
    parts.push(`${d.other_values.toLocaleString()} different values, most appearing once (like a name or ID)`);
  } else if (d.kind === "top_values") {
    const shown = d.bins.length;
    parts.push(
      d.other_values > 0
        ? `Top ${shown} of ${(shown + d.other_values).toLocaleString()} values; the other ${d.other_values.toLocaleString()} cover ${d.other_count.toLocaleString()} rows`
        : `${shown} ${shown === 1 ? "value" : "values"}`,
    );
  } else if (d.kind === "timeline") {
    parts.push(`${d.bins[0].label} to ${d.bins[d.bins.length - 1].label}, ${PERIOD[d.period ?? ""] ?? ""}`.trim());
  } else if (col.statistics) {
    const s = col.statistics;
    parts.push(`${fmt(s.min)} to ${fmt(s.max)}, median ${fmt(s.median)}`);
    if (s.outlier_count > 0 && s.outlier_low !== null && s.outlier_high !== null) {
      // Name only the sides that have outliers.
      const sides = [
        s.min < s.outlier_low ? `below ${fmt(s.outlier_low)}` : null,
        s.max > s.outlier_high ? `above ${fmt(s.outlier_high)}` : null,
      ].filter(Boolean);
      parts.push(
        `${s.outlier_count.toLocaleString()} ${s.outlier_count === 1 ? "outlier" : "outliers"} (${sides.join(" or ")})`,
      );
    }
  }
  if (col.null_count > 0) parts.push(`${col.null_count.toLocaleString()} missing, not shown`);
  return parts.join(" · ");
}

function Columns({ d, total }: { d: ColumnDistributionOut; total: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...d.bins.map((b) => b.count), 1);
  const n = d.bins.length;
  const active = hover === null ? null : d.bins[hover];
  const perBar = d.kind === "values" && n <= 12 && d.bins.every((b) => b.label.length <= 4);
  // A histogram's axis shows its outer edges; other charts their first and last bars.
  const ends =
    d.kind === "histogram" && d.bins[0].start !== null && d.bins[n - 1].end !== null
      ? [fmt(d.bins[0].start), fmt(d.bins[n - 1].end as number)]
      : [d.bins[0].label, d.bins[n - 1].label];

  return (
    <div className="flex flex-col gap-1">
      <div className="relative h-24" onMouseLeave={() => setHover(null)}>
        {active && hover !== null && (
          <div
            className="pointer-events-none absolute -top-1 z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded-md border border-border bg-card px-2 py-1 text-xs shadow-pop"
            style={{ left: `${Math.min(85, Math.max(15, ((hover + 0.5) / n) * 100))}%` }}
            data-testid="distribution-tooltip"
          >
            <span className="font-medium">{active.label}</span>
            <span className="text-muted-foreground">
              {" "}
              · {active.count.toLocaleString()} {active.count === 1 ? "row" : "rows"} ({share(active.count, total)})
            </span>
          </div>
        )}
        {/* Peak gridline with its value: the one y-axis tick. */}
        <div className="pointer-events-none absolute inset-x-0 top-0 border-t border-border" />
        <span className="pointer-events-none absolute right-0 top-0.5 text-[10px] text-muted-foreground">
          {max.toLocaleString()}
        </span>
        <div className="absolute inset-0 flex items-end justify-center gap-[2px] border-b border-border">
          {d.bins.map((bin, i) => (
            <div
              key={`${bin.label}-${i}`}
              className="flex h-full max-w-[24px] flex-1 items-end"
              onMouseEnter={() => setHover(i)}
              data-testid="distribution-bar"
            >
              {bin.count > 0 && (
                <div
                  className={`w-full rounded-t-[4px] bg-[rgb(var(--chart-bar))] transition-opacity ${
                    hover !== null && hover !== i ? "opacity-60" : ""
                  }`}
                  style={{ height: `${Math.max(2, (bin.count / max) * 100)}%` }}
                />
              )}
            </div>
          ))}
        </div>
      </div>
      {perBar ? (
        // Few separate values: each bar gets its own label, in the same slots as the bars.
        <div className="flex justify-center gap-[2px] text-[11px] text-muted-foreground">
          {d.bins.map((bin, i) => (
            <span key={`${bin.label}-${i}`} className="max-w-[24px] flex-1 truncate text-center">
              {bin.label}
            </span>
          ))}
        </div>
      ) : (
        <div className="flex justify-between gap-2 text-[11px] text-muted-foreground">
          <span className="truncate">{ends[0]}</span>
          {(n > 1 || d.kind === "histogram") && <span className="truncate">{ends[1]}</span>}
        </div>
      )}
    </div>
  );
}

function RankedBars({ d, total }: { d: ColumnDistributionOut; total: number }) {
  const max = Math.max(...d.bins.map((b) => b.count), 1);
  return (
    <ul className="flex flex-col gap-1.5">
      {d.bins.map((bin) => (
        <li
          key={bin.label}
          className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_auto] items-center gap-2 text-xs"
          title={`${bin.label}: ${bin.count.toLocaleString()} rows (${share(bin.count, total)})`}
          data-testid="distribution-bar"
        >
          <span className="truncate">{bin.label}</span>
          <span className="h-3">
            <span
              className="block h-full rounded-r-[4px] bg-[rgb(var(--chart-bar))]"
              style={{ width: `${Math.max(1, (bin.count / max) * 100)}%`, maxWidth: "100%" }}
            />
          </span>
          <span className="text-right tabular-nums text-muted-foreground">{bin.count.toLocaleString()}</span>
        </li>
      ))}
    </ul>
  );
}

function BinTable({ col }: { col: ColumnProfileOut }) {
  const d = col.distribution!;
  const total = col.row_count - col.null_count;
  const valueHeader = d.kind === "timeline" ? "Period" : d.kind === "top_values" ? "Value" : "Range";
  return (
    <table className="data-table text-xs" data-testid="distribution-table">
      <thead>
        <tr>
          <th>{valueHeader}</th>
          <th className="text-right">Rows</th>
          <th className="text-right">Share</th>
        </tr>
      </thead>
      <tbody>
        {d.bins.map((bin, i) => (
          <tr key={`${bin.label}-${i}`}>
            <td>{bin.label}</td>
            <td className="text-right tabular-nums">{bin.count.toLocaleString()}</td>
            <td className="text-right tabular-nums">{share(bin.count, total)}</td>
          </tr>
        ))}
        {d.kind === "top_values" && d.other_count > 0 && (
          <tr>
            <td className="text-muted-foreground">Other ({d.other_values.toLocaleString()} values)</td>
            <td className="text-right tabular-nums">{d.other_count.toLocaleString()}</td>
            <td className="text-right tabular-nums">{share(d.other_count, total)}</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

function summary(col: ColumnProfileOut): string {
  const d = col.distribution;
  if (!d || d.bins.length === 0) return caption(col);
  const top = d.bins.reduce((a, b) => (b.count > a.count ? b : a));
  return `${col.name}: ${caption(col)}. Most rows: ${top.label} (${top.count.toLocaleString()}).`;
}

export function ColumnDistributions({ columns }: { columns: ColumnProfileOut[] }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="flex flex-col gap-3" data-testid="column-distributions">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">How the values are spread</h2>
          <p className="text-xs text-muted-foreground">
            Each column&apos;s values, counted in ranges, by period or by value. Hover a bar for its count.
          </p>
        </div>
        <button
          type="button"
          className="text-xs text-primary hover:underline"
          onClick={() => setAsTable((t) => !t)}
          data-testid="distributions-table-toggle"
        >
          {asTable ? "Show as charts" : "Show as table"}
        </button>
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {columns.map((col) => {
          const d = col.distribution;
          const total = col.row_count - col.null_count;
          const drawable = d && d.bins.length > 0;
          return (
            <div key={col.name} className="card-pad flex flex-col gap-3" data-testid="column-distribution">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium" data-testid="column-distribution-name">
                    {col.name}
                  </span>
                  <span className="chip shrink-0">{col.inferred_type}</span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground" data-testid="column-distribution-caption">
                  {caption(col)}
                </p>
              </div>
              {drawable &&
                (asTable ? (
                  <BinTable col={col} />
                ) : (
                  <div role="img" aria-label={summary(col)}>
                    {d.kind === "top_values" ? <RankedBars d={d} total={total} /> : <Columns d={d} total={total} />}
                  </div>
                ))}
            </div>
          );
        })}
      </div>
    </section>
  );
}
