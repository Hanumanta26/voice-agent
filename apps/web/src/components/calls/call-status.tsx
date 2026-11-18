import { Badge } from "@/components/ui/badge";
import type { CallStatus } from "@/lib/api/client";

const LABELS: Record<CallStatus, string> = {
  QUEUED: "Queued",
  RINGING: "Ringing",
  IN_PROGRESS: "In progress",
  COMPLETED: "Completed",
  CALL_ENDED: "Ended by caller",
  FAILED: "Failed",
};

export function CallStatusBadge({ status }: { status: CallStatus }) {
  const variant = status === "FAILED" ? "destructive" : status === "IN_PROGRESS" ? "default" : "secondary";
  return <Badge variant={variant}>{LABELS[status]}</Badge>;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "—";
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
