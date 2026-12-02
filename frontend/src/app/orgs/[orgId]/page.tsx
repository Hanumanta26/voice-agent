"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, KeyRound, PhoneCall, Radio, Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { DayColumns, HBar, StatTile } from "@/components/charts/stats";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { humanize, percent, timeAgo } from "@/lib/format";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const PERIODS = [7, 30, 90] as const;
const NEXT_STEPS = [
  { href: "/agents", title: "Build your first agent", text: "Start from a template, then test it in the browser.", icon: Bot },
  { href: "/team", title: "Invite your team", text: "Add people and give each a role.", icon: Users },
  { href: "/developers", title: "Create an API key", text: "Let your systems start calls and read results.", icon: KeyRound },
];
const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound", INBOUND: "Inbound" };

function change(now: number, before: number): number | null {
  return before > 0 ? (now - before) / before : null;
}

export default function OrgDashboard() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const [days, setDays] = useState<number>(30);

  const { data: org } = useQuery({
    queryKey: ["org", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });
  const summary = (d: number) => ({
    queryKey: ["analytics", orgId, d],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls/analytics/summary", { params: { path: { org_id: orgId }, query: { days: d } } })),
  });
  const { data: stats, isLoading } = useQuery(summary(days));
  // Twice the period, so the previous period is the difference.
  const { data: wide } = useQuery(summary(days * 2));
  const { data: calls } = useQuery({
    queryKey: ["calls", orgId, "recent"],
    refetchInterval: 10_000,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { limit: 50 } } })),
  });
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId } } })),
  });
  const agentName = (id: string | null) => agents?.find((a) => a.id === id)?.name ?? "Deleted agent";

  const live = calls?.filter((c) => LIVE_STATUSES.has(c.status)) ?? [];
  const recent = calls?.filter((c) => !LIVE_STATUSES.has(c.status)).slice(0, 6) ?? [];
  const t = stats?.totals;
  const prev = t && wide ? { calls: wide.totals.calls - t.calls, connected: wide.totals.connected - t.connected } : null;
  const nothingYet = !isLoading && t?.calls === 0 && (calls?.length ?? 0) === 0;

  return (
    <>
      <PageHeader
        title={org?.name ?? "Dashboard"}
        description="How your calls are going."
        action={
          <div className="flex items-center gap-3">
            {role && <Badge variant="secondary">{humanize(role.toLowerCase())}</Badge>}
            <div role="radiogroup" aria-label="Period" className="inline-flex rounded-lg border bg-muted/40 p-0.5">
              {PERIODS.map((p) => (
                <button
                  key={p}
                  role="radio"
                  aria-checked={days === p}
                  onClick={() => setDays(p)}
                  className={cn(
                    "min-h-8 rounded-md px-3 text-sm text-muted-foreground transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    days === p && "bg-background font-medium text-foreground shadow-xs",
                  )}
                >
                  {p} days
                </button>
              ))}
            </div>
          </div>
        }
      />

      {nothingYet ? (
        <div className="space-y-6">
          <EmptyState
            icon={PhoneCall}
            title="No calls yet"
            description="Build an agent and talk to it in the browser. Phone calls and campaigns show up here once they run."
          />
          <NextSteps orgId={orgId} />
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {t ? (
              <>
                <StatTile
                  label="Phone calls"
                  value={t.calls}
                  change={prev && change(t.calls, prev.calls)}
                  hint={`vs previous ${days} days`}
                />
                <StatTile
                  label="Connect rate"
                  value={percent(t.connect_rate)}
                  hint={`${t.connected} of ${t.calls} picked up`}
                />
                <StatTile
                  label="Average call"
                  value={formatDuration(t.avg_duration_s)}
                  hint={`${Math.round(t.total_minutes)} min talked in total`}
                />
                <StatTile
                  label="Live now"
                  tone={live.length ? "live" : undefined}
                  value={live.length}
                  icon={live.length ? <Radio className="size-4 text-live motion-safe:animate-pulse" /> : undefined}
                  hint={org ? `of ${org.concurrency_limit} phone lines` : undefined}
                />
              </>
            ) : (
              Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[118px] rounded-xl" />)
            )}
          </div>

          <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Calls per day</CardTitle>
              </CardHeader>
              <CardContent>{stats ? <DayColumns data={stats.by_day} days={days} /> : <Skeleton className="h-52" />}</CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Outcomes</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {stats && stats.outcomes.length === 0 && (
                  <p className="text-sm text-muted-foreground">Outcomes appear after the first answered calls are analysed.</p>
                )}
                {stats?.outcomes.slice(0, 7).map((o) => (
                  <HBar key={o.outcome} label={humanize(o.outcome)} value={o.count} max={stats.outcomes[0].count} />
                ))}
                {stats && stats.failures.length > 0 && (
                  <div className="border-t pt-3">
                    <p className="mb-2 text-xs font-medium text-muted-foreground">Did not connect</p>
                    <div className="space-y-2">
                      {stats.failures.slice(0, 4).map((f) => (
                        <HBar key={f.reason} label={humanize(f.reason)} value={f.count} max={stats.failures[0].count} />
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="font-heading text-base">Live calls</CardTitle>
                {live.length > 0 && <span className="text-xs text-muted-foreground">Updates every 10 s</span>}
              </CardHeader>
              <CardContent>
                {live.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No calls running right now.</p>
                ) : (
                  <ul className="divide-y">
                    {live.map((c) => (
                      <li key={c.id}>
                        <Link
                          href={`/orgs/${orgId}/calls/${c.id}`}
                          className="flex items-center gap-3 py-2.5 text-sm hover:text-primary"
                        >
                          <Waveform />
                          <span className="min-w-0 flex-1 truncate font-medium">{agentName(c.agent_id)}</span>
                          <CallStatusBadge status={c.status} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="font-heading text-base">Recent calls</CardTitle>
                <Link href={`/orgs/${orgId}/calls`} className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
                  All calls <ArrowRight className="size-3.5" />
                </Link>
              </CardHeader>
              <CardContent>
                {recent.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Finished calls show up here.</p>
                ) : (
                  <ul className="divide-y">
                    {recent.map((c) => (
                      <li key={c.id}>
                        <Link
                          href={`/orgs/${orgId}/calls/${c.id}`}
                          className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-0.5 py-2.5 text-sm sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto_auto] hover:[&_.name]:text-primary"
                        >
                          <span className="name truncate font-medium">{agentName(c.agent_id)}</span>
                          <span className="hidden truncate text-muted-foreground sm:block">
                            {DIRECTION[c.direction] ?? c.direction}
                            {c.to_number && ` · ${c.to_number}`}
                          </span>
                          <span className="hidden text-right text-muted-foreground tabular-nums sm:block">
                            {formatDuration(c.duration_s)}
                          </span>
                          <span className="row-span-2 sm:row-span-1">
                            <CallStatusBadge status={c.status} />
                          </span>
                          <span className="text-xs text-muted-foreground sm:hidden">{timeAgo(c.created_at)}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

function Waveform() {
  const heights = [40, 75, 55, 95, 60, 80, 45];
  return (
    <span className="flex h-4 w-8 items-center gap-[2px]" aria-hidden="true">
      {heights.map((h, i) => (
        <span
          key={i}
          className="w-[2px] rounded-full bg-success motion-safe:animate-pulse"
          style={{ height: `${h}%`, animationDelay: `${i * 120}ms` }}
        />
      ))}
    </span>
  );
}

function NextSteps({ orgId }: { orgId: string }) {
  return (
    <div className="grid gap-4 md:grid-cols-3">
      {NEXT_STEPS.map(({ href, title, text, icon: Icon }) => (
        <Link
          key={href}
          href={`/orgs/${orgId}${href}`}
          className="group rounded-xl border bg-card p-5 transition-colors hover:border-primary/40 hover:bg-primary/[0.03]"
        >
          <span className="mb-3 grid size-9 place-items-center rounded-lg bg-primary/10 text-primary">
            <Icon className="size-4" />
          </span>
          <h3 className="font-heading font-bold">{title}</h3>
          <p className="mt-1 text-sm text-muted-foreground">{text}</p>
          <span className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary">
            Open <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
          </span>
        </Link>
      ))}
    </div>
  );
}
