"use client";
import { useOrg } from "@/lib/queries/org";
import { useNow } from "@/lib/clock";

export function TrialBalance({ orgId }: { orgId: string }) {
  const { data: org } = useOrg(orgId);
  const now = useNow();
  if (!org || org.plan !== "TRIAL") return null;
  const left = org.trial_seconds_left ?? 0;
  const total = org.trial_seconds_limit || left;
  const days = Math.ceil(
    (new Date(org.trial_ends_at ?? 0).getTime() - now) / 86400000,
  );
  const out = left < 30 || (now > 0 && days <= 0);
  return (
    <aside className="mb-5 rounded-lg border bg-muted/40 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <strong>
          Free credit: {Math.floor(left / 60)}:
          {String(left % 60).padStart(2, "0")} of {Math.round(total / 60)}{" "}
          minutes left
        </strong>
        <span className="text-sm text-muted-foreground">
          {!now
            ? ""
            : days > 0
              ? `${days} day${days === 1 ? "" : "s"} left`
              : "Trial ended"}
        </span>
      </div>
      <div className="mt-2 h-1.5 rounded bg-muted">
        <div
          className="h-1.5 rounded bg-primary"
          style={{
            width: `${Math.min(100, (left / Math.max(1, total)) * 100)}%`,
          }}
        />
      </div>
      <p className="mt-2 text-sm text-muted-foreground">
        {out
          ? "Your free credit is used up. Contact us and the platform team can add more minutes."
          : "Calls in the playground use these minutes. Need more? Contact us and the platform team can add credit."}
      </p>
    </aside>
  );
}
