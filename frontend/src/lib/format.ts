/** Parse an API timestamp. The API stores UTC; one without a zone (e.g. from SQLite) is read as UTC, not local time. */
export function parseDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
}

/** "just now", "4 min ago", "3 h ago", "yesterday", then a short date. Future times: "in 4 min", "in 3 h".
 * In components, render <TimeAgo date=... /> instead: it keeps the label current. */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const diff = Math.round((now - parseDate(iso).getTime()) / 1000);
  if (diff < -45) {
    const s = -diff;
    if (s < 3600) return `in ${Math.round(s / 60)} min`;
    if (s < 86_400) return `in ${Math.round(s / 3600)} h`;
    return parseDate(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  }
  const s = Math.max(0, diff);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86_400) return `${Math.round(s / 3600)} h ago`;
  if (s < 172_800) return "yesterday";
  return parseDate(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function fullDate(iso: string): string {
  return parseDate(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Offset of `iso` from `start`, as m:ss (for transcript timestamps). */
export function clockFrom(start: string | null | undefined, iso: string): string {
  if (!start) return parseDate(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const s = Math.max(0, Math.round((parseDate(iso).getTime() - parseDate(start).getTime()) / 1000));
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

/** Latency: 850 -> "850 ms", 1240 -> "1.24 s". */
export function ms(value: number | null | undefined): string {
  if (value == null) return "—";
  return value < 1000 ? `${Math.round(value)} ms` : `${(value / 1000).toFixed(2)} s`;
}

/** A rate that may be unknown (no calls yet). */
export function rate(value: number | null | undefined): string {
  return value == null ? "—" : `${(value * 100).toFixed(value < 0.1 && value > 0 ? 1 : 0)}%`;
}

/** Money stored in paise (100 paise = ₹1): 15050 -> "₹150.50", -300 -> "-₹3.00". */
export function inr(paise: number): string {
  return (paise / 100).toLocaleString("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });
}

export function usd(value: number): string {
  return value.toLocaleString(undefined, { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", maximumFractionDigits: value < 10 ? 2 : 0 });
}

/** 1234 -> "1,234"; 12.34 -> "12.3". */
export function num(value: number, digits = 0): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: digits });
}
