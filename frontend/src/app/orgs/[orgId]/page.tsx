"use client";

import { ArrowRight, AudioLines, Bot, PhoneCall, Plus, Radio, CalendarDays } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { CallTrend } from "@/components/charts/call-trend";
import { HBar } from "@/components/charts/stats";
import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { humanize } from "@/lib/format";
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
  const [scope, setScope] = useState("");
  const analytics = useCallAnalytics(orgId, days, scope || undefined);
  const stats = analytics.data;
  // Twice the period, so the previous period is the difference.
  const { data: wide } = useCallAnalytics(orgId, days * 2, scope || undefined);
  const recentCalls = useRecentCalls(orgId, scope || undefined);
  const calls = recentCalls.data;
  const { data: agents } = useAgents(orgId);
  const agentName = (id: string | null) => agents?.find((a) => a.id === id)?.name ?? "Deleted agent";

  const live = calls?.filter((c) => LIVE_STATUSES.has(c.status)) ?? [];
  const recent = calls?.filter((c) => !LIVE_STATUSES.has(c.status)).slice(0, 6) ?? [];
  const t = stats?.totals;
  const prev = t && wide ? { calls: wide.totals.calls - t.calls, connected: wide.totals.connected - t.connected } : null;
  const history = `/orgs/${orgId}/calls`;
  const filter = scope ? "&agent=" + encodeURIComponent(scope) : "";
  const delta = t && prev ? change(t.calls, prev.calls) : null;
  const nothingYet = !scope && t?.calls === 0 && calls?.length === 0;
  const hasAgent = agents?.some((agent) => agent.current_version);
  const next = hasAgent
    ? { label: "Open playground", href: scope && agents?.some(a => a.id === scope && a.current_version) ? "playground?agent=" + scope : "playground", icon: AudioLines }
    : agents?.length
      ? { label: "Open agents", href: "agents", icon: Bot }
      : { label: "Create an agent", href: "agents/new", icon: Plus };
  const canStart = canBuildAgents(role) && !!agents;

  return (
    <>
      <PageHeader
        title={org?.name ?? "Dashboard"}
        description={nothingYet ? undefined : "Call performance"}
        action={!nothingYet && canStart && (
          <Link className={cn(buttonVariants({ size: "lg" }), "max-md:min-h-11")} href={`/orgs/${orgId}/${next.href}`}>
            <next.icon /> {next.label}
          </Link>
        )}
      />

      <TrialBalance orgId={orgId} />
      {nothingYet ? (
        <section className="surface grid items-center gap-7 bg-linear-to-br from-card to-accent/45 p-5 sm:p-8 lg:grid-cols-[1.2fr_1fr]">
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
          <ul className="divide-y rounded-xl border bg-card px-4">
            <li className="flex items-center gap-3 py-3.5 text-sm"><Bot className="size-4 shrink-0 text-primary" /> Build an agent</li>
            <li className="flex items-center gap-3 py-3.5 text-sm"><AudioLines className="size-4 shrink-0 text-primary" /> Test the conversation in your browser</li>
            <li className="flex items-center gap-3 py-3.5 text-sm"><PhoneCall className="size-4 shrink-0 text-primary" /> Review the transcript in Calls</li>
          </ul>
        </section>
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex h-10 items-center gap-2 rounded-lg border bg-card px-3">
              <Bot size={16} className="shrink-0 text-muted-foreground" />
              <select aria-label="Dashboard agent" className="max-w-44 bg-card text-sm" value={scope} onChange={e => setScope(e.target.value)}>
                <option value="">All agents</option>
                {agents?.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            </label>
            <label className="flex h-10 items-center gap-2 rounded-lg border bg-card px-3">
              <CalendarDays size={16} className="text-muted-foreground" />
              <select aria-label="Reporting period" className="bg-card text-sm" value={days} onChange={e => setDays(Number(e.target.value))}>
                {PERIODS.map(p => <option key={p} value={p}>Last {p} days</option>)}
              </select>
            </label>
            <Link href={history + "?status=live" + filter} className="inline-flex min-h-10 items-center gap-2 text-sm font-medium hover:text-primary sm:ml-auto">
              <Radio size={16} className={live.length ? "text-live" : "text-muted-foreground"} />
              {calls ? live.length : "—"} live now <ArrowRight size={14} />
            </Link>
          </div>
          {!stats && analytics.isError ? <LoadError title="Call performance couldn’t load." retry={() => void analytics.refetch()} /> :
            !stats || !t ? <Skeleton className="h-96" /> :
            <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,2.2fr)_minmax(280px,1fr)]">
              <CallTrend key={scope + days} data={stats.by_day} totals={t} since={stats.since} days={days + 1}
                history={history + "?type=phone" + filter}
                comparison={delta === null ? undefined : `${delta >= 0 ? "+" : ""}${Math.round(delta * 100)}% vs prior ${days}d`} />
              <div className="surface flex h-full flex-col gap-4 p-5">
                <h2 className="text-lg font-semibold">Call outcomes</h2>
                {stats.outcomes.length === 0 && <p className="text-sm text-muted-foreground">No analyzed outcomes in this period.</p>}
                {stats.outcomes.slice(0,5).map(o => (
                  <HBar key={o.outcome} label={humanize(o.outcome)} value={o.count} max={stats.outcomes[0].count} />
                ))}
                {!!stats.failures.length && <details className="text-sm">
                  <summary className="font-medium text-destructive">{t.failed} failed to connect</summary>
                  <div className="mt-3 grid gap-2">{stats.failures.map(f => <HBar key={f.reason} label={humanize(f.reason)} value={f.count} max={stats.failures[0].count} />)}</div>
                </details>}
                <dl className="mt-auto grid grid-cols-2 gap-3 border-t pt-4 text-xs text-muted-foreground">
                  <div><dt>Average call</dt><dd className="mt-1 text-lg font-semibold text-foreground">{t.connected ? formatDuration(t.avg_duration_s) : "—"}</dd></div>
                  <div><dt>Talk time</dt><dd className="mt-1 text-lg font-semibold text-foreground">{Math.round(t.total_minutes)} min</dd></div>
                </dl>
              </div>
            </div>
          }
          <Card className="gap-3 pb-0">
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Recent activity</CardTitle>
              <Link href={history + (scope ? "?agent=" + scope : "")} className="inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline">All calls <ArrowRight size={15} /></Link>
            </CardHeader>
            <CardContent className="px-0">
              {!calls && recentCalls.isError ? <LoadError title="Recent calls couldn’t load." retry={() => void recentCalls.refetch()} /> :
                !calls ? <Skeleton className="h-20" /> : calls.length === 0 ?
                <p className="px-5 pb-5 text-sm text-muted-foreground">No calls for this agent yet.</p> :
                <ul className="divide-y border-t">
                  {[...live,...recent].map(c => (
                    <li key={c.id}>
                      <Link href={history + "/" + c.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-5 py-3 text-sm hover:bg-muted/60 sm:grid-cols-[minmax(0,1fr)_1fr_6rem_7rem_7rem]">
                        <span className="flex min-w-0 items-center gap-2 font-medium"><PhoneCall className={cn("size-4 shrink-0 text-muted-foreground", LIVE_STATUSES.has(c.status) && "text-live")} /><span className="truncate">{agentName(c.agent_id)}</span></span>
                        <span className="hidden truncate text-muted-foreground sm:block">{DIRECTION[c.direction]} {c.direction === "INBOUND" ? c.from_number : c.to_number}</span>
                        <span className="hidden tabular-nums sm:block">{formatDuration(c.duration_s)}</span>
                        <span className="row-start-2 text-xs text-muted-foreground sm:row-start-auto"><TimeAgo date={c.created_at} /></span>
                        <span className="text-right"><CallStatusBadge status={c.status} /></span>
                      </Link>
                    </li>
                  ))}
                </ul>}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
