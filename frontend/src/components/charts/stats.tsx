"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** One headline number with a label and, when known, its change against the previous period. */
export function StatTile({
  label,
  value,
  hint,
  change,
  tone,
  icon,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  change?: number | null;
  tone?: "live";
  icon?: ReactNode;
}) {
  return (
    <div className="surface min-w-0 p-3.5 sm:p-5">
      <div className="flex items-center justify-between gap-2 text-[13px] font-medium text-muted-foreground">
        {label}
        {icon && <span className="inline-flex shrink-0 items-center justify-center rounded-lg bg-muted p-1 text-primary sm:p-2 [&_svg]:size-4">{icon}</span>}
      </div>
      <div className={cn("mt-2 font-heading text-[28px] leading-tight font-semibold tracking-tight wrap-anywhere tabular-nums sm:text-[32px]", tone === "live" && "text-live")}>
        {value}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        {change != null && Number.isFinite(change) && (
          <span className={cn("inline-flex items-center font-semibold", change >= 0 ? "text-success" : "text-destructive")}>
            {change >= 0 ? <ArrowUpRight className="size-3.5" /> : <ArrowDownRight className="size-3.5" />}
            {Math.abs(Math.round(change * 100))}%
          </span>
        )}
        {hint}
      </div>
    </div>
  );
}

/** A labelled horizontal bar with its value in its own column. */
export function HBar({ label, value, max, suffix }: { label: string; value: number; max: number; suffix?: string }) {
  return (
    <div className="grid grid-cols-[minmax(0,8.5rem)_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span className="text-xs leading-snug text-muted-foreground wrap-anywhere sm:text-sm" title={label}>{label}</span>
      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary" style={{ width: `${(value / Math.max(1, max)) * 100}%` }} />
      </div>
      <span className="text-right font-medium tabular-nums">
        {value}
        {suffix}
      </span>
    </div>
  );
}

/** Last `days` days as columns of one value, with empty days filled in. */
export function ValueColumns({
  data,
  days,
  format,
  label,
}: {
  data: { day: string; value: number; note?: string }[];
  days: number;
  format: (value: number) => string;
  label: string;
}) {
  const byDay = new Map(data.map((d) => [d.day, d]));
  const end = new Date();
  const cols = Array.from({ length: days }, (_, i) => {
    const d = new Date(end);
    d.setDate(end.getDate() - (days - 1 - i));
    const key = d.toISOString().slice(0, 10);
    return byDay.get(key) ?? { day: key, value: 0 };
  });
  const max = Math.max(1e-9, ...cols.map((c) => c.value));
  const dayLabel = (key: string) => new Date(`${key}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const every = days <= 14 ? 2 : days <= 31 ? 5 : 15;
  return (
    <div>
      <div className="flex h-44 items-end gap-[3px] border-b" role="img" aria-label={label}>
        {cols.map((c) => (
          <div
            key={c.day}
            className="group flex h-full min-w-0 flex-1 flex-col justify-end"
            title={`${dayLabel(c.day)}: ${format(c.value)}${"note" in c && c.note ? ` · ${c.note}` : ""}`}
          >
            <div
              className="rounded-t-[3px] bg-primary group-hover:brightness-110"
              style={{ height: `${(c.value / max) * 100}%`, minHeight: c.value > 0 ? 2 : 0 }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1.5 flex gap-[3px] text-[11px] text-muted-foreground">
        {cols.map((c, i) => (
          <div key={c.day} className="min-w-0 flex-1 overflow-visible whitespace-nowrap">
            {i % every === 0 ? dayLabel(c.day) : ""}
          </div>
        ))}
      </div>
    </div>
  );
}
