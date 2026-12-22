"use client";

import { RefreshCw } from "lucide-react";

import { CheckBadge, UpdatedAt } from "@/components/admin/admin-ui";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ms } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAdminHealth } from "@/lib/queries/admin";

const GROUPS = [
  { key: "core", title: "Core" },
  { key: "voice", title: "Voice and telephony" },
  { key: "jobs", title: "Background work" },
  { key: "integrations", title: "Integrations" },
] as const;

const SUMMARY = {
  ok: { title: "Everything is working", text: "All checks passed.", className: "border-success/30 bg-success/[0.05]" },
  warn: { title: "Working, with warnings", text: "Calls go through, but something needs a look.", className: "border-warning/30 bg-warning/[0.06]" },
  down: { title: "Something is down", text: "Calls may be failing. Start with the red checks.", className: "border-destructive/30 bg-destructive/[0.05]" },
  off: { title: "Not set up", text: "", className: "" },
};

/** Every dependency the calling service needs, checked live. */
export default function HealthPage() {
  const { data, isLoading, isFetching, refetch, dataUpdatedAt } = useAdminHealth();

  return (
    <>
      <PageHeader
        title="System health"
        description="Live checks of the database, the phone switch and call controller, our phone line, the voice runtime and background jobs."
        action={
          <div className="flex items-center gap-3">
            <UpdatedAt at={dataUpdatedAt} every="15 s" />
            <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
              <RefreshCw className={cn(isFetching && "motion-safe:animate-spin")} /> Check now
            </Button>
          </div>
        }
      />
      {isLoading || !data ? (
        <Skeleton className="h-64 rounded-xl" />
      ) : (
        <div className="space-y-6">
          <div className={cn("flex items-center justify-between gap-4 rounded-xl border p-5", SUMMARY[data.status].className)}>
            <div>
              <p className="font-heading text-lg font-bold">{SUMMARY[data.status].title}</p>
              <p className="text-sm text-muted-foreground">{SUMMARY[data.status].text}</p>
            </div>
            <CheckBadge status={data.status} className="text-base" />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            {GROUPS.map((g) => {
              const checks = data.checks.filter((c) => c.group === g.key);
              if (!checks.length) return null;
              return (
                <Card key={g.key}>
                  <CardHeader>
                    <CardTitle className="font-heading text-base">{g.title}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ul className="divide-y">
                      {checks.map((c) => (
                        <li key={c.key} className="flex items-start justify-between gap-4 py-3 first:pt-0 last:pb-0">
                          <div className="min-w-0">
                            <p className="text-sm font-medium">{c.label}</p>
                            <p className="text-xs text-muted-foreground">{c.detail}</p>
                          </div>
                          <div className="shrink-0 text-right">
                            <CheckBadge status={c.status} />
                            {c.latency_ms != null && <p className="text-xs text-muted-foreground tabular-nums">{ms(c.latency_ms)}</p>}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}
