"use client";

import { useNow } from "@/lib/clock";
import { fullDate, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * "4 min ago" (or "in 3 min" for a future time) that keeps itself current. Hover shows the exact date and time.
 * Use this instead of calling timeAgo() in render, which freezes the label until the data reloads.
 */
export function TimeAgo({ date, className }: { date: string; className?: string }) {
  const now = useNow();
  return (
    <time dateTime={date} title={fullDate(date)} className={cn("whitespace-nowrap", className)} suppressHydrationWarning>
      {now ? timeAgo(date, now) : " "}
    </time>
  );
}
