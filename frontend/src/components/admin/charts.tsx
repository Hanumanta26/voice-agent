"use client";

import { useEffect, useRef, useState } from "react";

import { ms } from "@/lib/format";
import { cn } from "@/lib/utils";

// Charts for the admin console. Outcome colours are the app's status tokens and always come with words
// (legend + hover readout); magnitudes use the single brand hue. One y-axis per chart.

export type HourOutcome = { hour: string; completed: number; ended_early: number; failed: number };

const OUTCOMES = [
  { key: "completed", label: "Completed", swatch: "bg-success" },
  { key: "ended_early", label: "Ended by caller", swatch: "bg-muted-foreground/45" },
  { key: "failed", label: "Failed", swatch: "bg-destructive" },
] as const;

function hourLabel(iso: string) {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/** Calls per hour, stacked by how they ended. Hover a column to read it. */
export function HourlyOutcomes({ data }: { data: HourOutcome[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const totals = data.map((d) => d.completed + d.ended_early + d.failed);
  const max = Math.max(1, ...totals);
  const sum = (k: (typeof OUTCOMES)[number]["key"]) => data.reduce((n, d) => n + d[k], 0);
  const shown = hover != null ? data[hover] : null;

  return (
    <div>
      <div className="mb-3 flex min-h-5 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {shown ? (
          <>
            <span className="font-medium text-foreground">{hourLabel(shown.hour)}</span>
            {OUTCOMES.map((o) => (
              <span key={o.key} className="inline-flex items-center gap-1.5">
                <span className={cn("size-2.5 rounded-sm", o.swatch)} />
                {o.label} <span className="font-medium text-foreground tabular-nums">{shown[o.key]}</span>
              </span>
            ))}
          </>
        ) : (
          OUTCOMES.map((o) => (
            <span key={o.key} className="inline-flex items-center gap-1.5">
              <span className={cn("size-2.5 rounded-sm", o.swatch)} />
              {o.label} <span className="font-medium text-foreground tabular-nums">{sum(o.key)}</span>
            </span>
          ))
        )}
      </div>
      <div
        className="flex h-40 items-end gap-[3px] border-b"
        role="img"
        aria-label={`Calls per hour for the last 24 hours: ${OUTCOMES.map((o) => `${sum(o.key)} ${o.label.toLowerCase()}`).join(", ")}`}
        onMouseLeave={() => setHover(null)}
      >
        {data.map((d, i) => (
          <div
            key={d.hour}
            className={cn("flex h-full min-w-0 flex-1 cursor-default flex-col justify-end rounded-t-sm", hover === i && "bg-muted/70")}
            onMouseEnter={() => setHover(i)}
          >
            <div className="flex flex-col gap-[2px]" style={{ height: `${(totals[i] / max) * 100}%` }}>
              {d.failed > 0 && <div className="rounded-t-[3px] bg-destructive" style={{ flex: d.failed }} />}
              {d.ended_early > 0 && <div className="bg-muted-foreground/45 first:rounded-t-[3px]" style={{ flex: d.ended_early }} />}
              {d.completed > 0 && <div className="bg-success first:rounded-t-[3px]" style={{ flex: d.completed }} />}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-muted-foreground">
        <span>{data[0] && hourLabel(data[0].hour)}</span>
        <span>{data[12] && hourLabel(data[12].hour)}</span>
        <span>Now</span>
      </div>
    </div>
  );
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export type LatencyDay = { day: string; p50_reply_ms: number | null; p95_reply_ms: number | null };

const TARGET_MS = 1200;

/** Median and 95th-percentile reply time per day, against the 1.2 s target. Hover for the day's values. */
export function LatencyChart({ data, days }: { data: LatencyDay[]; days: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const byDay = new Map(data.map((d) => [d.day, d]));
  const end = new Date();
  const cols = Array.from({ length: days }, (_, i) => {
    const d = new Date(end);
    d.setDate(end.getDate() - (days - 1 - i));
    const key = d.toISOString().slice(0, 10);
    return byDay.get(key) ?? { day: key, p50_reply_ms: null, p95_reply_ms: null };
  });
  const height = 200;
  const pad = { top: 12, right: 12, bottom: 22, left: 52 };
  const values = cols.flatMap((c) => [c.p50_reply_ms, c.p95_reply_ms]).filter((v): v is number => v != null);
  // Round axis steps (100, 200, 250, 500 ms, 1 s, ...) with four gridlines.
  const rawStep = (Math.max(TARGET_MS * 1.25, ...values) * 1.05) / 4;
  const step = [100, 200, 250, 500, 1000, 2000, 2500, 5000, 10_000].find((s) => s >= rawStep) ?? Math.ceil(rawStep / 10_000) * 10_000;
  const top = step * 4;
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const x = (i: number) => pad.left + (cols.length === 1 ? plotW / 2 : (i / (cols.length - 1)) * plotW);
  const y = (v: number) => pad.top + plotH - (v / top) * plotH;
  const ticks = [0, 1, 2, 3, 4].map((i) => i * step);

  function path(key: "p50_reply_ms" | "p95_reply_ms") {
    let d = "";
    let drawing = false;
    cols.forEach((c, i) => {
      const v = c[key];
      if (v == null) {
        drawing = false;
        return;
      }
      d += `${drawing ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      drawing = true;
    });
    return d;
  }

  const dayLabel = (key: string) => new Date(`${key}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const shown = hover != null ? cols[hover] : null;

  function onMove(e: React.MouseEvent<SVGRectElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const rel = (e.clientX - box.left) / box.width;
    setHover(Math.max(0, Math.min(cols.length - 1, Math.round(rel * (cols.length - 1)))));
  }

  if (values.length === 0) {
    return (
      <p className="flex h-[200px] items-center justify-center rounded-lg border border-dashed text-sm text-muted-foreground">
        No measured calls in this period. Reply times arrive when calls end.
      </p>
    );
  }

  return (
    <div ref={ref} className="relative">
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 rounded-full bg-primary" /> 95th percentile
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 rounded-full bg-primary/40" /> Median
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-4 border-t border-dashed border-muted-foreground" /> Target {ms(TARGET_MS)}
        </span>
      </div>
      <svg width={width} height={height} role="img" aria-label="Reply time per day: median and 95th percentile">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} className="stroke-border" strokeWidth={1} />
            <text x={pad.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px] tabular-nums">
              {ms(t)}
            </text>
          </g>
        ))}
        <line
          x1={pad.left}
          x2={width - pad.right}
          y1={y(TARGET_MS)}
          y2={y(TARGET_MS)}
          className="stroke-muted-foreground"
          strokeDasharray="4 4"
          strokeWidth={1}
        />
        <path d={path("p50_reply_ms")} fill="none" className="stroke-primary/40" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <path d={path("p95_reply_ms")} fill="none" className="stroke-primary" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {[0, Math.floor((cols.length - 1) / 2), cols.length - 1].map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : i === cols.length - 1 ? "end" : "middle"} className="fill-muted-foreground text-[10px]">
            {dayLabel(cols[i].day)}
          </text>
        ))}
        {shown && hover != null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.top} y2={pad.top + plotH} className="stroke-muted-foreground/50" strokeWidth={1} />
            {shown.p95_reply_ms != null && (
              <circle cx={x(hover)} cy={y(shown.p95_reply_ms)} r={4.5} className="fill-primary stroke-card" strokeWidth={2} />
            )}
            {shown.p50_reply_ms != null && (
              <circle cx={x(hover)} cy={y(shown.p50_reply_ms)} r={4.5} className="fill-primary/40 stroke-card" strokeWidth={2} />
            )}
          </g>
        )}
        <rect
          x={pad.left}
          y={pad.top}
          width={plotW}
          height={plotH}
          fill="transparent"
          onMouseMove={onMove}
          onMouseLeave={() => setHover(null)}
        />
      </svg>
      {shown && hover != null && (
        <div
          className="pointer-events-none absolute top-8 z-10 rounded-lg border bg-popover px-3 py-2 text-xs shadow-md"
          style={{ left: Math.min(x(hover) + 12, width - 160) }}
        >
          <div className="mb-1 font-medium">{dayLabel(shown.day)}</div>
          <div className="flex justify-between gap-4">
            <span className="text-muted-foreground">95th percentile</span>
            <span className="font-medium tabular-nums">{ms(shown.p95_reply_ms)}</span>
          </div>
          <div className="flex justify-between gap-4">
            <span className="text-muted-foreground">Median</span>
            <span className="font-medium tabular-nums">{ms(shown.p50_reply_ms)}</span>
          </div>
        </div>
      )}
    </div>
  );
}

/** Used against a limit, e.g. live calls of an organization's phone lines. Turns amber at 80%, red when full. */
export function Meter({ value, max, label }: { value: number; max: number; label?: string }) {
  const share = max > 0 ? Math.min(1, value / max) : value > 0 ? 1 : 0;
  const tone = share >= 1 ? "bg-destructive" : share >= 0.8 ? "bg-warning" : "bg-primary";
  return (
    <div className="flex items-center gap-3" title={label}>
      <div
        className="h-2 flex-1 overflow-hidden rounded-full bg-muted"
        role="meter"
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-label={label}
      >
        <div className={cn("h-full rounded-full transition-[width]", tone)} style={{ width: `${share * 100}%` }} />
      </div>
      <span className="w-14 text-right text-xs font-medium tabular-nums">
        {value} / {max}
      </span>
    </div>
  );
}

/** A small stacked bar of three shares with labels, e.g. completed / ended by caller / failed. */
export function OutcomeBar({ completed, ended, failed }: { completed: number; ended: number; failed: number }) {
  const total = completed + ended + failed;
  if (!total) return <p className="text-sm text-muted-foreground">No finished calls in this period.</p>;
  const parts = [
    { label: "Completed", value: completed, swatch: "bg-success" },
    { label: "Ended by caller", value: ended, swatch: "bg-muted-foreground/45" },
    { label: "Failed", value: failed, swatch: "bg-destructive" },
  ];
  return (
    <div>
      <div className="flex h-3 gap-[2px] overflow-hidden rounded-full" role="img" aria-label={parts.map((p) => `${p.value} ${p.label}`).join(", ")}>
        {parts.map((p) => p.value > 0 && <div key={p.label} className={p.swatch} style={{ flex: p.value }} title={`${p.label}: ${p.value}`} />)}
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
        {parts.map((p) => (
          <div key={p.label}>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span className={cn("size-2.5 rounded-sm", p.swatch)} />
              {p.label}
            </div>
            <div className="mt-0.5 text-sm font-semibold tabular-nums">
              {Math.round((p.value / total) * 100)}% <span className="font-normal text-muted-foreground">({p.value})</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
