import { Bot, User } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type TranscriptTurn = { key: string; who: "agent" | "person"; text: string; time?: string; pending?: boolean };

/** A conversation as chat bubbles: the agent on the left, the person on the right. */
export function TranscriptView({ turns, empty, footer }: { turns: TranscriptTurn[]; empty: ReactNode; footer?: ReactNode }) {
  if (turns.length === 0) {
    return <div className="grid min-h-40 place-items-center px-6 py-10 text-center text-sm text-muted-foreground">{empty}</div>;
  }
  return (
    <ol className="space-y-4">
      {turns.map((t) => {
        const agent = t.who === "agent";
        return (
          <li key={t.key} className={cn("flex items-end gap-2.5", !agent && "flex-row-reverse")}>
            <span
              className={cn(
                "grid size-7 shrink-0 place-items-center rounded-full",
                agent ? "bg-primary/12 text-primary" : "bg-muted text-muted-foreground",
              )}
              aria-hidden="true"
            >
              {agent ? <Bot className="size-3.5" /> : <User className="size-3.5" />}
            </span>
            <div className={cn("max-w-[78%] space-y-1", !agent && "items-end text-right")}>
              <div className="text-xs text-muted-foreground">
                <span className="font-medium text-foreground/80">{agent ? "Agent" : "Caller"}</span>
                {t.time && <span className="tabular-nums"> · {t.time}</span>}
              </div>
              <p
                className={cn(
                  "inline-block rounded-2xl px-3.5 py-2 text-left text-sm leading-relaxed",
                  agent ? "rounded-bl-md bg-muted" : "rounded-br-md bg-primary text-primary-foreground",
                  t.pending && "opacity-70",
                )}
              >
                {t.text}
              </p>
            </div>
          </li>
        );
      })}
      {footer}
    </ol>
  );
}
