import type { CallStatus } from "@/lib/api/client";
import { cn } from "@/lib/utils";

type Tone = "live" | "success" | "warning" | "danger" | "neutral";

const STATES: Record<CallStatus, { label: string; tone: Tone; live?: boolean }> = {
  QUEUED: { label: "Queued", tone: "warning" },
  RINGING: { label: "Ringing", tone: "warning", live: true },
  IN_PROGRESS: { label: "In progress", tone: "live", live: true },
  COMPLETED: { label: "Completed", tone: "success" },
  CALL_ENDED: { label: "Ended by caller", tone: "neutral" },
  FAILED: { label: "Failed", tone: "danger" },
};

const TONES: Record<Tone, string> = {
  live: "bg-live/12 text-live",
  success: "bg-success/12 text-success",
  warning: "bg-warning/15 text-warning",
  danger: "bg-destructive/12 text-destructive",
  neutral: "bg-muted text-muted-foreground",
};

/** A coloured pill with the state in words (never colour alone). Live states pulse. */
export function StatusPill({ tone, live, children }: { tone: Tone; live?: boolean; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
      )}
    >
      <span className="relative flex size-1.5">
        {live && <span className="absolute inset-0 rounded-full bg-current opacity-60 motion-safe:animate-ping" />}
        <span className="relative size-1.5 rounded-full bg-current" />
      </span>
      {children}
    </span>
  );
}

export function CallStatusBadge({ status }: { status: CallStatus }) {
  const s = STATES[status];
  return (
    <StatusPill tone={s.tone} live={s.live}>
      {s.label}
    </StatusPill>
  );
}

export const LIVE_STATUSES: ReadonlySet<CallStatus> = new Set(["QUEUED", "RINGING", "IN_PROGRESS"]);

/** 161 -> "2m 41s", 41 -> "41s". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "—";
  const s = Math.round(seconds);
  const m = Math.floor(s / 60);
  return m ? `${m}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}
