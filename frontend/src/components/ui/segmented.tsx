"use client";

import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A row of mutually exclusive choices, e.g. tabs or a period switch. */
export function Segmented<T extends string | number>({
  value,
  onChange,
  options,
  label,
  className,
  role = "tablist",
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: ReactNode; badge?: ReactNode }[];
  label: string;
  className?: string;
  role?: "tablist" | "radiogroup";
}) {
  const itemRole = role === "tablist" ? "tab" : "radio";
  return (
    <div role={role} aria-label={label} className={cn("inline-flex max-w-full overflow-x-auto rounded-lg border bg-muted/40 p-1", className)}>
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={String(o.value)}
            type="button"
            role={itemRole}
            aria-selected={itemRole === "tab" ? active : undefined}
            aria-checked={itemRole === "radio" ? active : undefined}
            onClick={() => onChange(o.value)}
            tabIndex={active ? 0 : -1}
            onKeyDown={event => {
              const index = options.indexOf(o);
              const count = options.length;
              const targets: Record<string, number> = {
                Home: 0, End: count - 1, ArrowRight: (index + 1) % count, ArrowLeft: (index + count - 1) % count,
              };
              const target = targets[event.key];
              if (target === undefined) return;
              event.preventDefault();
              onChange(options[target].value);
              const button = event.currentTarget.parentElement?.children[target];
              if (button instanceof HTMLButtonElement) button.focus();
            }}
            className={cn(
              "inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-md px-3 text-sm whitespace-nowrap text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
              active && "bg-card font-semibold text-primary shadow-xs",
            )}
          >
            {o.label}
            {o.badge}
          </button>
        );
      })}
    </div>
  );
}
