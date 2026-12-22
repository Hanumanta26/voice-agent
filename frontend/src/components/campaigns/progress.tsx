"use client";

import { useEffect, useState } from "react";

import { StatusPill } from "@/components/calls/call-status";
import type { Schemas } from "@/lib/api/client";
import { cn } from "@/lib/utils";

type CampaignStatus = Schemas["CampaignStatus"];
type ContactStatus = Schemas["ContactStatus"];
export type Progress = Schemas["CampaignProgress"];

const CAMPAIGN: Record<CampaignStatus, { label: string; tone: "live" | "success" | "warning" | "danger" | "neutral"; live?: boolean }> = {
  DRAFT: { label: "Draft", tone: "neutral" },
  RUNNING: { label: "Running", tone: "live", live: true },
  PAUSED: { label: "Paused", tone: "warning" },
  COMPLETED: { label: "Completed", tone: "success" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
};

export function CampaignStatusPill({ status }: { status: CampaignStatus }) {
  const s = CAMPAIGN[status];
  return (
    <StatusPill tone={s.tone} live={s.live}>
      {s.label}
    </StatusPill>
  );
}

export const CONTACT: Record<ContactStatus, { label: string; tone: "live" | "success" | "warning" | "danger" | "neutral"; live?: boolean }> = {
  PENDING: { label: "Waiting", tone: "neutral" },
  CALLING: { label: "On a call", tone: "live", live: true },
  DONE: { label: "Reached", tone: "success" },
  EXHAUSTED: { label: "Not reached", tone: "danger" },
  DND: { label: "Do not call", tone: "warning" },
  SKIPPED: { label: "No consent", tone: "warning" },
};

export function ContactStatusPill({ status }: { status: ContactStatus }) {
  const s = CONTACT[status];
  return (
    <StatusPill tone={s.tone} live={s.live}>
      {s.label}
    </StatusPill>
  );
}

const SEGMENTS: { key: keyof Omit<Progress, "total">; label: string; className: string }[] = [
  { key: "done", label: "Reached", className: "bg-success" },
  { key: "exhausted", label: "Not reached", className: "bg-destructive/70" },
  { key: "dnd", label: "Do not call", className: "bg-warning/70" },
  { key: "skipped", label: "No consent", className: "bg-warning/40" },
  { key: "calling", label: "On a call", className: "bg-primary motion-safe:animate-pulse" },
];

export function finishedCount(p: Progress): number {
  return p.done + p.exhausted + p.dnd + p.skipped;
}

/** One bar split by contact outcome; the empty part is contacts still waiting. */
export function ProgressBar({ progress, size = "md", legend }: { progress: Progress; size?: "sm" | "md"; legend?: boolean }) {
  const total = Math.max(1, progress.total);
  return (
    <div>
      <div
        className={cn("flex overflow-hidden rounded-full bg-muted", size === "sm" ? "h-1.5" : "h-3")}
        role="img"
        aria-label={`${finishedCount(progress)} of ${progress.total} contacts finished`}
      >
        {SEGMENTS.map((s) =>
          progress[s.key] > 0 ? (
            <div key={s.key} className={cn("h-full transition-all", s.className)} style={{ width: `${(progress[s.key] / total) * 100}%` }} />
          ) : null,
        )}
      </div>
      {legend && (
        <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {SEGMENTS.map((s) => (
            <li key={s.key} className="inline-flex items-center gap-2">
              <span className={cn("size-2.5 rounded-sm", s.className)} />
              <span className="text-muted-foreground">{s.label}</span>
              <span className="font-semibold tabular-nums">{progress[s.key]}</span>
            </li>
          ))}
          <li className="inline-flex items-center gap-2">
            <span className="size-2.5 rounded-sm bg-muted ring-1 ring-border" />
            <span className="text-muted-foreground">Waiting</span>
            <span className="font-semibold tabular-nums">{progress.pending}</span>
          </li>
        </ul>
      )}
    </div>
  );
}

function minutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + (m || 0);
}

function nowIn(timezone: string): number {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: timezone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(
    new Date(),
  );
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return get("hour") * 60 + get("minute");
}

/** A 24-hour strip with the calling window shaded and a marker at the current time in the campaign's time zone. */
export function CallingHours({ start, end, timezone }: { start: string; end: string; timezone: string }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const tick = () => setNow(nowIn(timezone));
    const first = setTimeout(tick, 0);
    const id = setInterval(tick, 60_000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [timezone]);
  const a = minutes(start);
  const b = minutes(end);
  const inside = now != null && now >= a && now < b;
  const pct = (m: number) => `${(m / 1440) * 100}%`;
  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-sm">
        <span className="text-muted-foreground">
          Calls go out {start.slice(0, 5)} to {end.slice(0, 5)} ({timezone.replace("Asia/Kolkata", "India time")})
        </span>
        {now != null && (
          <span className={cn("text-xs font-medium", inside ? "text-success" : "text-muted-foreground")}>
            {inside ? "Inside calling hours now" : "Outside calling hours now"}
          </span>
        )}
      </div>
      <div className="relative h-6 rounded-md bg-muted">
        <div className="absolute inset-y-0 rounded-md bg-success/25 ring-1 ring-success/40" style={{ left: pct(a), width: pct(Math.max(0, b - a)) }} />
        {now != null && (
          <div className="absolute -inset-y-1 w-0.5 rounded-full bg-foreground" style={{ left: pct(now) }} title="Now" />
        )}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted-foreground tabular-nums">
        {["00", "06", "12", "18", "24"].map((h) => (
          <span key={h}>{h}:00</span>
        ))}
      </div>
    </div>
  );
}
