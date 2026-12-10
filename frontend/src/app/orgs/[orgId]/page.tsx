"use client";

import { ArrowRight, AudioLines, Bot, PhoneCall, Plus, Radio } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { DayColumns, HBar, StatTile } from "@/components/charts/stats";
import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { humanize, percent } from "@/lib/format";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { TrialBalance } from "@/components/agents/trial-balance";
import { useOrg } from "@/lib/queries/org";
import { useCallAnalytics, useRecentCalls } from "@/lib/queries/calls";
import { useAgents } from "@/lib/queries/agents";

const PERIODS = [7, 30, 90] as const;
const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound", INBOUND: "Inbound" };

function change(now: number, before: number): number | null {
  return before > 0 ? (now - before) / before : null;
}

export default function OrgDashboard() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const [days, setDays] = useState<number>(30);

  const { data: org } = useOrg(orgId);
  const analytics = useCallAnalytics(orgId, days);
  const stats = analytics.data;
  // Twice the period, so the previous period is the difference.
  const { data: wide } = useCallAnalytics(orgId, days * 2);
  const recentCalls = useRecentCalls(orgId);
  const calls = recentCalls.data;
  const { data: agents } = useAgents(orgId);
  const agentName = (id: string | null) => agents?.find((a) => a.id === id)?.name ?? "Deleted agent";

  const live = calls?.filter((c) => LIVE_STATUSES.has(c.status)) ?? [];
  const recent = calls?.filter((c) => !LIVE_STATUSES.has(c.status)).slice(0, 6) ?? [];
  const t = stats?.totals;
  const prev = t && wide ? { calls: wide.totals.calls - t.calls, connected: wide.totals.connected - t.connected } : null;
  const nothingYet = t?.calls === 0 && calls?.length === 0;
  const hasAgent = agents?.some((agent) => agent.current_version);
  const next = hasAgent
    ? { label: "Open playground", href: "playground", icon: AudioLines }
    : agents?.length
      ? { label: "Open agents", href: "agents", icon: Bot }
      : { label: "Create an agent", href: "agents/new", icon: Plus };
  const canStart = canBuildAgents(role) && !!agents;

  return (
    <>
      <PageHeader
        title={org?.name ?? "Dashboard"}
        description="Track call performance and see what’s running in your workspace."
        action={!nothingYet && canStart && (
          <Link className={cn(buttonVariants({ size: "lg" }), "max-md:min-h-11")} href={`/orgs/${orgId}/${next.href}`}>
            <next.icon /> {next.label}
          </Link>
        )}
      />

      <TrialBalance orgId={orgId} />
      {nothingYet ? (
        <section className="grid items-center gap-7 rounded-2xl border bg-card p-5 sm:p-8 lg:grid-cols-[1.2fr_1fr]">
          <div>
            <span className="mb-5 grid size-12 place-items-center rounded-2xl bg-primary/10 text-primary">
              <AudioLines className="size-6" aria-hidden="true" />
            </span>
            <h2 className="font-heading text-2xl font-bold sm:text-3xl">
              {canStart
                ? (hasAgent ? "Run your first test call" : agents.length ? "Get your agent ready to test" : "Set up your first voice agent")
                : "No calls yet"}
            </h2>
            <p className="mt-2 max-w-lg text-sm leading-relaxed text-muted-foreground">
              {canStart
                ? (hasAgent
                  ? "Choose your agent in the playground and speak to it in your browser."
                  : agents.length
                    ? "Save a version of an agent to make it available for test calls."
                    : "Start with a template, then make the conversation your own.")
                : "Call activity will appear here once someone in your workspace starts a call."}
            </p>
            {canStart && (
              <Link className={cn(buttonVariants({ size: "lg" }), "mt-5 max-md:min-h-11")} href={`/orgs/${orgId}/${next.href}`}>
                <next.icon /> {next.label}
              </Link>
            )}
          </div>
          <ul className="divide-y rounded-xl border bg-muted/50 px-4">
            <li className="flex items-center gap-3 py-3.5 text-sm"><Bot className="size-4 shrink-0 text-primary" /> Build an agent</li>
            <li className="flex items-center gap-3 py-3.5 text-sm"><AudioLines className="size-4 shrink-0 text-primary" /> Test the conversation in your browser</li>
            <li className="flex items-center gap-3 py-3.5 text-sm"><PhoneCall className="size-4 shrink-0 text-primary" /> Review the transcript in Calls</li>
          </ul>
        </section>
      ) : !stats && analytics.isError ? (
        <LoadError title="Call performance couldn’t load." retry={() => void analytics.refetch()} />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-heading text-lg font-semibold">Call performance</h2>
            <div role="group" aria-label="Reporting period" className="flex rounded-lg border bg-card p-0.5">
              {PERIODS.map((period) => (
                <button key={period} type="button" aria-pressed={days === period} onClick={() => setDays(period)}
                  className={cn("min-h-9 rounded-md px-3 text-sm text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring", days === period && "bg-primary/10 font-semibold text-primary")}
                >
                  {period} days
                </button>
              ))}
            </div>
          </div>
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
                {!calls && recentCalls.isError ? <LoadError title="Live calls couldn’t load." retry={() => void recentCalls.refetch()} /> : !calls ? <Skeleton className="h-9" /> :
                live.length === 0 ? (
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
                {!calls && recentCalls.isError ? <LoadError title="Recent calls couldn’t load." retry={() => void recentCalls.refetch()} /> : !calls ? <Skeleton className="h-9" /> :
                recent.length === 0 ? (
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
                          <span className="text-xs text-muted-foreground sm:hidden"><TimeAgo date={c.created_at} /></span>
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
