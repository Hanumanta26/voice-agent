"use client";

import Link from "next/link";
import { useState } from "react";

import { LatencyChart, OutcomeBar } from "@/components/admin/charts";
import { END_REASON } from "@/components/admin/labels";
import { HBar, StatTile } from "@/components/charts/stats";
import { PageHeader } from "@/components/shell/app-shell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { selectClass } from "@/components/ui/fields";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { humanize, ms, num, rate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAdminOrgs, useAdminQuality } from "@/lib/queries/admin";

/** How the calls sound: reply speed, how they end, and which agents struggle. */
export default function QualityPage() {
  const [days, setDays] = useState(7);
  const [orgId, setOrgId] = useState("");
  const [includeWeb, setIncludeWeb] = useState(false);

  const { data: orgs } = useAdminOrgs();
  const { data: q, isLoading } = useAdminQuality({ days, include_web: includeWeb, org_id: orgId });
  const l = q?.latency;
  const finished = q?.outcomes.finished ?? 0;

  return (
    <>
      <PageHeader
        title="Call quality"
        description="Reply time is measured per turn: from the caller stopping to the agent's first sound. Target under 1.2 s for 95% of turns."
      />

      <div className="mb-6 flex flex-wrap items-center gap-3">
        <Segmented
          label="Period"
          role="radiogroup"
          value={days}
          onChange={setDays}
          options={[
            { value: 1, label: "24 h" },
            { value: 7, label: "7 days" },
            { value: 30, label: "30 days" },
            { value: 90, label: "90 days" },
          ]}
        />
        <select aria-label="Organization" className={cn(selectClass, "w-auto min-w-48")} value={orgId} onChange={(e) => setOrgId(e.target.value)}>
          <option value="">All organizations</option>
          {orgs?.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
        <label className="inline-flex items-center gap-2 text-sm text-muted-foreground">
          <input type="checkbox" checked={includeWeb} onChange={(e) => setIncludeWeb(e.target.checked)} className="size-4 accent-primary" />
          Include browser test calls
        </label>
      </div>

      {isLoading || !q || !l ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-[118px] rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label="Reply time (95%)"
              value={<span className={cn((l.p95_reply_ms ?? 0) > 2000 && "text-destructive")}>{ms(l.p95_reply_ms)}</span>}
              hint={`Median ${ms(l.p50_reply_ms)} over ${num(l.turns)} turns`}
            />
            <StatTile label="Agent join time (95%)" value={ms(q.agent_join_p95_ms)} hint={`Median ${ms(q.agent_join_p50_ms)} · inbound and browser calls`} />
            <StatTile
              label="Failed calls"
              value={rate(finished ? q.outcomes.failed / finished : null)}
              hint={`${num(q.outcomes.failed)} of ${num(finished)} finished calls`}
            />
            <StatTile
              label="Hung up within 10 s"
              value={rate(finished ? q.outcomes.early_hangups / finished : null)}
              hint="Often a bad opening line or a robotic voice"
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="font-heading text-base">Reply time per day</CardTitle>
              <CardDescription>{num(l.calls_measured)} calls measured</CardDescription>
            </CardHeader>
            <CardContent>
              <LatencyChart data={q.by_day} days={days} />
            </CardContent>
          </Card>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Where reply time goes</CardTitle>
                <CardDescription>Average per turn</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {[
                  { label: "Turn detection", value: l.avg_eou_ms },
                  { label: "LLM first token", value: l.avg_llm_ttft_ms },
                  { label: "Voice first audio", value: l.avg_tts_ttfb_ms },
                ].map((p) => (
                  <HBar
                    key={p.label}
                    label={p.label}
                    value={Math.round(p.value ?? 0)}
                    max={Math.max(1, l.avg_eou_ms ?? 0, l.avg_llm_ttft_ms ?? 0, l.avg_tts_ttfb_ms ?? 0)}
                    suffix=" ms"
                  />
                ))}
                <p className="pt-1 text-xs text-muted-foreground">
                  Interruptions per call: <span className="font-medium text-foreground">{l.interruptions_per_call ?? "—"}</span>
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">How calls ended</CardTitle>
              </CardHeader>
              <CardContent>
                <OutcomeBar completed={q.outcomes.completed} ended={q.outcomes.ended_by_caller} failed={q.outcomes.failed} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Why calls failed</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {q.failures.length === 0 && <p className="text-sm text-muted-foreground">No failed calls in this period.</p>}
                {q.failures.map((f) => (
                  <HBar key={f.reason} label={END_REASON[f.reason] ?? humanize(f.reason)} value={f.count} max={q.failures[0].count} />
                ))}
              </CardContent>
            </Card>
          </div>

          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle className="font-heading text-base">Agents to look at</CardTitle>
              <CardDescription>Slowest replies and most failures first. Agents with fewer than 3 finished calls are left out.</CardDescription>
            </CardHeader>
            {q.worst_agents.length === 0 ? (
              <CardContent>
                <p className="text-sm text-muted-foreground">Not enough calls yet to compare agents.</p>
              </CardContent>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/40 hover:bg-muted/40">
                    <TableHead className="pl-6">Agent</TableHead>
                    <TableHead>Organization</TableHead>
                    <TableHead className="text-right">Calls</TableHead>
                    <TableHead className="text-right">Reply (95%)</TableHead>
                    <TableHead className="pr-6 text-right">Failed</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {q.worst_agents.map((a) => (
                    <TableRow key={a.agent_id}>
                      <TableCell className="pl-6">
                        <Link href={`/orgs/${a.org_id}/agents/${a.agent_id}`} className="font-medium hover:text-primary">
                          {a.agent_name}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <Link href={`/admin/orgs/${a.org_id}`} className="text-muted-foreground hover:text-primary">
                          {a.org_name}
                        </Link>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{num(a.calls)}</TableCell>
                      <TableCell className={cn("text-right tabular-nums", (a.p95_reply_ms ?? 0) > 2000 && "font-medium text-destructive")}>
                        {ms(a.p95_reply_ms)}
                      </TableCell>
                      <TableCell className={cn("pr-6 text-right tabular-nums", a.failure_rate >= 0.25 && "font-medium text-destructive")}>
                        {rate(a.failure_rate)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
