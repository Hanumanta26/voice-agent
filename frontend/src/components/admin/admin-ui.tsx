"use client";

import { AlertOctagon, AlertTriangle, ChevronLeft, ChevronRight, CircleCheck, CircleDashed, Info, ShieldAlert, XCircle } from "lucide-react";
import { useCallback, useRef, useState, type FormEvent, type ReactNode } from "react";

import { EmptyState } from "@/components/shell/app-shell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/ui/copy-button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { textareaClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useMe } from "@/lib/hooks";
import { cn } from "@/lib/utils";

/**
 * Non-admins get a clear explanation instead of a broken page. While the user is still loading the page renders
 * (it shows its own skeletons), so Next can prerender it; the API refuses non-admins either way.
 */
export function AdminGuard({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  if (me && !me.is_platform_admin) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Platform admins only"
        description="This console shows every organization on the platform. Ask a platform admin if you need access."
      />
    );
  }
  return <>{children}</>;
}

// --- reason prompt ------------------------------------------------------------------------------------

export type ReasonOptions = {
  title: string;
  description?: ReactNode;
  /** Label of the confirming button. */
  action: string;
  destructive?: boolean;
  /** When set, the admin must type this exact text (e.g. an org slug) to confirm. */
  confirmText?: string;
  /** Pre-filled reason; the admin can edit it. */
  defaultReason?: string;
};

type Pending = ReasonOptions & { resolve: (reason: string | null) => void };

/**
 * Sensitive admin actions ask why. The reason goes to the audit log with the action.
 * `const [dialog, ask] = useReasonPrompt()`; render `dialog`; `const reason = await ask({...})` (null = cancelled).
 */
export function useReasonPrompt(): [ReactNode, (options: ReasonOptions) => Promise<string | null>] {
  const [pending, setPending] = useState<Pending | null>(null);
  const [typed, setTyped] = useState("");
  const current = useRef<Pending | null>(null);

  const ask = useCallback((options: ReasonOptions) => {
    current.current?.resolve(null);
    return new Promise<string | null>((resolve) => {
      const next = { ...options, resolve };
      current.current = next;
      setTyped("");
      setPending(next);
    });
  }, []);

  function finish(reason: string | null) {
    current.current?.resolve(reason);
    current.current = null;
    setPending(null);
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    finish(String(new FormData(event.currentTarget).get("reason") ?? "").trim());
  }

  const blocked = !!pending?.confirmText && typed !== pending.confirmText;
  const dialog = (
    <Dialog open={!!pending} onOpenChange={(open) => !open && finish(null)}>
      <DialogContent className="sm:max-w-md">
        {pending && (
          <form onSubmit={onSubmit} className="space-y-4">
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">{pending.title}</DialogTitle>
              {pending.description && <DialogDescription>{pending.description}</DialogDescription>}
            </DialogHeader>
            <div className="space-y-1">
              <Label htmlFor="admin-reason">Reason</Label>
              <textarea
                id="admin-reason"
                name="reason"
                required
                minLength={3}
                maxLength={500}
                rows={3}
                defaultValue={pending.defaultReason}
                placeholder="e.g. Customer asked by email, ticket #123"
                className={textareaClass}
                autoFocus
              />
              <p className="text-xs text-muted-foreground">Saved in the audit log with your name.</p>
            </div>
            {pending.confirmText && (
              <div className="space-y-1">
                <Label htmlFor="admin-confirm">
                  Type <span className="font-mono font-semibold">{pending.confirmText}</span> to confirm
                </Label>
                <Input id="admin-confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
              </div>
            )}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => finish(null)}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={blocked}
                className={pending.destructive ? "bg-destructive text-background hover:bg-destructive/90" : undefined}
              >
                {pending.action}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
  return [dialog, ask];
}

// --- one-time password --------------------------------------------------------------------------------

/** Shows a one-time password once, with a copy button and a clear "you will not see this again". */
export function TempPasswordDialog({
  email,
  password,
  onClose,
}: {
  email: string;
  password: string | null;
  onClose: () => void;
}) {
  return (
    <Dialog open={!!password} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="font-heading text-lg">One-time password for {email}</DialogTitle>
          <DialogDescription>
            Give it to the user over a safe channel. They must choose their own password when they sign in.
          </DialogDescription>
        </DialogHeader>
        <div className="flex items-center gap-2 rounded-lg border bg-muted/40 p-3">
          <code className="min-w-0 flex-1 font-mono text-base font-semibold tracking-wide break-all">{password}</code>
          {password && <CopyButton text={password} label="Copy password" />}
        </div>
        <Alert>
          <AlertDescription>This is the only time it is shown. Close this once you have copied it.</AlertDescription>
        </Alert>
        <DialogFooter>
          <Button onClick={onClose}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --- small pieces -------------------------------------------------------------------------------------

type CheckStatus = "ok" | "warn" | "down" | "off";

const CHECK: Record<CheckStatus, { label: string; className: string; icon: typeof CircleCheck }> = {
  ok: { label: "Healthy", className: "text-success", icon: CircleCheck },
  warn: { label: "Degraded", className: "text-warning", icon: AlertTriangle },
  down: { label: "Down", className: "text-destructive", icon: XCircle },
  off: { label: "Not set up", className: "text-muted-foreground", icon: CircleDashed },
};

/** Health state as icon + word, never colour alone. */
export function CheckBadge({ status, className }: { status: CheckStatus; className?: string }) {
  const c = CHECK[status];
  const Icon = c.icon;
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-sm font-medium", c.className, className)}>
      <Icon className="size-4" />
      {c.label}
    </span>
  );
}

type Severity = "info" | "warning" | "critical";

const SEVERITY: Record<Severity, { label: string; className: string; ring: string; icon: typeof Info }> = {
  critical: { label: "Critical", className: "text-destructive", ring: "border-destructive/30 bg-destructive/[0.04]", icon: AlertOctagon },
  warning: { label: "Warning", className: "text-warning", ring: "border-warning/30 bg-warning/[0.05]", icon: AlertTriangle },
  info: { label: "Note", className: "text-primary", ring: "border-border bg-card", icon: Info },
};

export function severityStyle(severity: Severity) {
  return SEVERITY[severity];
}

/** Previous / next with "1–50 of 230". */
export function Pager({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit && offset === 0) return null;
  const end = Math.min(offset + limit, total);
  return (
    <div className="flex items-center justify-end gap-3 border-t px-4 py-3 text-sm text-muted-foreground">
      <span className="tabular-nums">
        {total ? offset + 1 : 0}–{end} of {total.toLocaleString()}
      </span>
      <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        <ChevronLeft />
      </Button>
      <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={end >= total} onClick={() => onChange(offset + limit)}>
        <ChevronRight />
      </Button>
    </div>
  );
}

/** A label above a value, for detail panels. */
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 truncate text-sm font-medium">{children}</dd>
    </div>
  );
}

/** Shown while the page refreshes in the background. */
export function UpdatedAt({ at, every }: { at: number; every?: string }) {
  if (!at) return null;
  return (
    <span className="text-xs text-muted-foreground">
      Updated {new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
      {every && ` · refreshes every ${every}`}
    </span>
  );
}
