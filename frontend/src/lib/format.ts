/** "just now", "4 min ago", "3 h ago", "yesterday", then a short date. */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86_400) return `${Math.round(s / 3600)} h ago`;
  if (s < 172_800) return "yesterday";
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function fullDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Offset of `iso` from `start`, as m:ss (for transcript timestamps). */
export function clockFrom(start: string | null | undefined, iso: string): string {
  if (!start) return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const s = Math.max(0, Math.round((new Date(iso).getTime() - new Date(start).getTime()) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** goal_met -> "Goal met". */
export function humanize(value: string): string {
  const s = value.replaceAll("_", " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}
