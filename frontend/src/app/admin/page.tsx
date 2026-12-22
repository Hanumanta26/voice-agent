"use client";

import { ArrowRight, Building2, CircleCheck, Phone, Radio, Users, TriangleAlert } from "lucide-react";
import Link from "next/link";

import { severityStyle, UpdatedAt } from "@/components/admin/admin-ui";
import { HourlyOutcomes, Meter } from "@/components/admin/charts";
import { StatTile } from "@/components/charts/stats";
import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ms, num, rate, usd } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAdminOverview } from "@/lib/queries/admin";

function change(now: number | null | undefined, before: number | null | undefined): number | null {
  return now != null && before ? (now - before) / before : null;
}

/** Platform command center: is the calling service healthy right now, and who needs a look. */
export default function CommandCenter() {
  const { data, isError, refetch, dataUpdatedAt } = useAdminOverview();
  const t = data?.last_24h;
  const p = data?.previous_24h;

  return (
    <>
      <PageHeader
        title="Command center"
        description="Monitor platform health, call traffic and customer activity."
        action={<Link className={buttonVariants({ size: "lg" })} href="/admin/live"><Radio /> View live calls</Link>}
      />

      {!data && isError ? (
        <LoadError title="Platform metrics couldn’t load." retry={() => void refetch()} />
      ) : !data || !t || !p ? (
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4 xl:gap-5">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-[118px] rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">Platform performance</h2>
            <UpdatedAt at={dataUpdatedAt} every="15 s" />
          </div>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4 xl:gap-5">
            <StatTile
              label="Calls running now"
              value={data.live.total}
              tone={data.live.total ? "live" : undefined}
              icon={<Radio className={data.live.total ? "text-live motion-safe:animate-pulse" : "text-muted-foreground"} />}
              hint={
                <span>
                  {data.live.in_progress} talking · {data.live.ringing} ringing · {data.live.queued} queued
                </span>
              }
            />
            <StatTile
              label="Phone calls (24 h)"
              icon={<Phone />}
              value={num(t.calls)}
              change={change(t.calls, p.calls)}
              hint="vs the 24 h before"
            />
            <StatTile
              label="Answer rate (outbound)"
              icon={<CircleCheck className="text-success" />}
              value={rate(t.answer_rate)}
              hint={`${num(t.outbound_connected)} of ${num(t.outbound)} picked up`}
            />
            <StatTile
              label="Failure rate"
              icon={<TriangleAlert className="text-warning" />}
              value={<span className={cn((t.failure_rate ?? 0) >= 0.1 && "text-destructive")}>{rate(t.failure_rate)}</span>}
              hint={`${num(t.failed)} calls failed · was ${rate(p.failure_rate)}`}
            />
          </div>

          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="font-heading text-base">Needs attention</CardTitle>
                {data.attention.length > 0 && <span className="text-xs text-muted-foreground">{data.attention.length} items</span>}
              </CardHeader>
              <CardContent>
                {data.attention.length === 0 ? (
                  <div className="flex items-center gap-3 rounded-lg border border-dashed p-4 text-sm">
                    <CircleCheck className="size-5 text-success" />
                    <div>
                      <p className="font-medium">All clear</p>
                      <p className="text-muted-foreground">No stuck calls, failure spikes or full phone lines right now.</p>
                    </div>
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {data.attention.map((a, i) => {
                      const s = severityStyle(a.severity);
                      const Icon = s.icon;
                      const body = (
                        <div className={cn("flex gap-3 rounded-lg border p-3 transition-colors", s.ring, a.href && "hover:border-primary/40")}>
                          <Icon className={cn("mt-0.5 size-4 shrink-0", s.className)} aria-label={s.label} />
                          <div className="min-w-0 flex-1">
                            <p className="text-sm font-medium">{a.title}</p>
                            <p className="text-xs text-muted-foreground">{a.detail}</p>
                          </div>
                          {a.href && <ArrowRight className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                        </div>
                      );
                      return <li key={`${a.kind}-${i}`}>{a.href ? <Link href={a.href}>{body}</Link> : body}</li>;
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Calls per hour, last 24 hours</CardTitle>
              </CardHeader>
              <CardContent>
                <HourlyOutcomes data={data.hourly} />
              </CardContent>
            </Card>
          </div>

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4 xl:gap-5">
            <StatTile
              label="Reply time (95%)"
              value={<span className={cn((t.p95_reply_ms ?? 0) > 2000 && "text-destructive")}>{ms(t.p95_reply_ms)}</span>}
              hint={`Median ${ms(t.p50_reply_ms)} · target under 1.2 s`}
            />
            <StatTile
              label="Minutes talked (24 h)"
              value={num(t.minutes)}
              change={change(t.minutes, p.minutes)}
              hint="vs the 24 h before"
            />
            <StatTile label="Provider cost (24 h)" value={usd(t.cost_usd)} change={change(t.cost_usd, p.cost_usd)} hint="estimated, USD" />
            <StatTile
              label="Customers"
              value={data.counts.orgs_active}
              hint={`${data.counts.orgs_suspended} suspended · ${num(data.counts.users)} users`}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <Card className="overflow-hidden">
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="font-heading text-base">Busiest organizations today</CardTitle>
                <Link href="/admin/orgs" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
                  All organizations <ArrowRight className="size-3.5" />
                </Link>
              </CardHeader>
              {data.top_orgs.length === 0 ? (
                <CardContent>
                  <p className="text-sm text-muted-foreground">No phone calls in the last 24 hours.</p>
                </CardContent>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow className="bg-muted/40 hover:bg-muted/40">
                      <TableHead className="pl-6">Organization</TableHead>
                      <TableHead className="text-right">Calls</TableHead>
                      <TableHead className="text-right">Minutes</TableHead>
                      <TableHead className="text-right">Usual / day</TableHead>
                      <TableHead className="pr-6 text-right">Failed</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.top_orgs.map((o) => {
                      const spike = o.minutes >= 3 * Math.max(o.usual_minutes, 1) && o.minutes >= 30;
                      return (
                        <TableRow key={o.org_id}>
                          <TableCell className="pl-6">
                            <Link href={`/admin/orgs/${o.org_id}`} className="font-medium hover:text-primary">
                              {o.name}
                            </Link>
                          </TableCell>
                          <TableCell className="text-right tabular-nums">{num(o.calls)}</TableCell>
                          <TableCell className="text-right tabular-nums">
                            {num(o.minutes, 1)}
                            {spike && <span className="ml-1.5 rounded bg-warning/15 px-1.5 py-0.5 text-[11px] font-medium text-warning">Spike</span>}
                          </TableCell>
                          <TableCell className="text-right text-muted-foreground tabular-nums">{num(o.usual_minutes, 1)}</TableCell>
                          <TableCell className={cn("pr-6 text-right tabular-nums", (o.failure_rate ?? 0) >= 0.25 && "font-medium text-destructive")}>
                            {rate(o.failure_rate)}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              )}
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Platform</CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">
                <div>
                  <div className="mb-1.5 flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">Phone lines in use</span>
                    <Link href="/admin/live" className="text-xs text-primary hover:underline">
                      Live calls
                    </Link>
                  </div>
                  <Meter value={data.live.total} max={data.live.capacity} label="Calls running against total phone lines" />
                </div>
                <dl className="grid grid-cols-2 gap-4 text-sm">
                  <Stat icon={Building2} label="Active organizations" value={data.counts.orgs_active} href="/admin/orgs" />
                  <Stat icon={Users} label="Platform admins" value={data.counts.platform_admins} href="/admin/users" />
                  <Stat icon={Phone} label="Numbers assigned" value={data.counts.numbers_assigned} href="/admin/numbers" />
                  <Stat icon={Phone} label="Numbers free" value={data.counts.numbers_free} href="/admin/numbers" />
                </dl>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

function Stat({ icon: Icon, label, value, href }: { icon: typeof Users; label: string; value: number; href: string }) {
  return (
    <Link href={href} className="group rounded-lg border p-3 transition-colors hover:border-primary/40">
      <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Icon className="size-3.5" />
        {label}
      </dt>
      <dd className="mt-1 font-heading text-xl font-bold tabular-nums group-hover:text-primary">{value}</dd>
    </Link>
  );
}
