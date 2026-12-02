"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";

const NEXT_STEPS = [
  { href: "/team", title: "Invite your team", text: "Add people and give each a role." },
  { href: "/developers", title: "Create an API key", text: "Let your systems start calls and read results." },
  { href: "/agents", title: "Build your first agent", text: "Start from a template, then test it in the browser." },
];

export default function OrgDashboard() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const { data: org } = useQuery({
    queryKey: ["org", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });

  const [days, setDays] = useState(30);
  const { data: stats } = useQuery({
    queryKey: ["analytics", orgId, days],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls/analytics/summary", { params: { path: { org_id: orgId }, query: { days } } })),
  });

  return (
    <>
      <PageHeader
        title={org?.name ?? "Dashboard"}
        description="How your calls are going."
        action={role && <Badge variant="secondary">Your role: {role}</Badge>}
      />
      {stats && (
        <div className="mb-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium">Last {days} days</h2>
            <select
              aria-label="Period"
              className="rounded-md border bg-background px-2 py-1 text-sm"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            >
              <option value={7}>7 days</option>
              <option value={30}>30 days</option>
              <option value={90}>90 days</option>
            </select>
          </div>
          <div className="grid gap-4 sm:grid-cols-4">
            <Stat label="Phone calls" value={String(stats.totals.calls)} />
            <Stat label="Connected" value={`${Math.round(stats.totals.connect_rate * 100)}%`} hint={`${stats.totals.connected} picked up`} />
            <Stat label="Average call" value={`${Math.round(stats.totals.avg_duration_s)} s`} hint={`${stats.totals.total_minutes} min talked`} />
            <Stat label="Failed to connect" value={String(stats.totals.failed)} hint={stats.failures.map((f) => `${f.reason} ${f.count}`).join(" · ")} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Outcomes</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                {stats.outcomes.length === 0 && <p className="text-muted-foreground">No finished conversations yet.</p>}
                {stats.outcomes.map((o) => (
                  <Bar key={o.outcome} label={o.outcome.replaceAll("_", " ")} value={o.count} max={stats.outcomes[0].count} />
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Calls per day</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                {stats.by_day.length === 0 && <p className="text-muted-foreground">No calls in this period.</p>}
                {stats.by_day.slice(-10).map((d) => (
                  <Bar key={d.day} label={d.day.slice(5)} value={d.calls} max={Math.max(...stats.by_day.map((x) => x.calls))} note={`${d.connected} connected`} />
                ))}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
      <div className="grid gap-4 md:grid-cols-3">
        {NEXT_STEPS.map((s) => (
          <Link key={s.href} href={`/orgs/${orgId}${s.href}`}>
            <Card className="h-full transition-colors hover:bg-muted/50">
              <CardHeader>
                <CardTitle className="text-base">{s.title}</CardTitle>
                <CardDescription>{s.text}</CardDescription>
              </CardHeader>
            </Card>
          </Link>
        ))}
      </div>
      {org && (
        <Card className="mt-6">
          <CardHeader>
            <CardTitle className="text-base">Organization</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm sm:grid-cols-3">
            <div>
              <span className="text-muted-foreground">Slug</span>
              <div className="font-mono">{org.slug}</div>
            </div>
            <div>
              <span className="text-muted-foreground">Status</span>
              <div>{org.status}</div>
            </div>
            <div>
              <span className="text-muted-foreground">Concurrent calls allowed</span>
              <div>{org.concurrency_limit}</div>
            </div>
          </CardContent>
        </Card>
      )}
    </>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl tabular-nums">{value}</CardTitle>
      </CardHeader>
      {hint && <CardContent className="text-xs text-muted-foreground">{hint}</CardContent>}
    </Card>
  );
}

function Bar({ label, value, max, note }: { label: string; value: number; max: number; note?: string }) {
  return (
    <div className="flex items-center gap-3">
      <span className="w-28 truncate capitalize text-muted-foreground">{label}</span>
      <div className="h-3 flex-1 overflow-hidden rounded bg-muted">
        <div className="h-full bg-primary" style={{ width: `${(value / Math.max(1, max)) * 100}%` }} />
      </div>
      <span className="w-28 text-right tabular-nums">
        {value}
        {note && <span className="text-xs text-muted-foreground"> · {note}</span>}
      </span>
    </div>
  );
}
