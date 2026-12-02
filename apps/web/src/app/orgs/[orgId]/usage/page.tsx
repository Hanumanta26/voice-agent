"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { PageHeader } from "@/components/shell/app-shell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

const usd = (n: number) => `$${n.toFixed(2)}`;

export default function UsagePage() {
  const orgId = useOrgId()!;
  const [days, setDays] = useState(30);
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId } } })),
  });
  const { data, error } = useQuery({
    queryKey: ["usage", orgId, days],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/usage", { params: { path: { org_id: orgId }, query: { days } } })),
  });
  const agentName = (id: string | null) => agents?.find((a) => a.id === id)?.name ?? "Deleted agent";

  if (error) return <p className="text-sm text-muted-foreground">{error.message}</p>;
  const t = data?.totals;
  const max = Math.max(1, ...(data?.by_day.map((d) => d.minutes) ?? []));

  return (
    <>
      <PageHeader
        title="Usage"
        description="Connected minutes and estimated cost. Minutes are rounded up to 6 seconds; costs are estimates from our per-minute rates."
        action={
          <select
            aria-label="Period"
            className="rounded-md border bg-background px-2 py-1 text-sm"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        }
      />
      <div className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-3">
          <Stat label="Calls" value={t ? String(t.calls) : "…"} />
          <Stat label="Minutes" value={t ? t.minutes.toFixed(1) : "…"} />
          <Stat label="Estimated cost" value={t ? usd(t.cost_usd) : "…"} hint={t ? `speech-to-text ${usd(t.stt_usd)} · AI ${usd(t.llm_usd)} · voice ${usd(t.tts_usd)}` : ""} />
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Minutes per day</CardTitle>
            <CardDescription>Days with no calls are left out.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1">
            {data?.by_day.length === 0 && <p className="text-sm text-muted-foreground">No calls in this period.</p>}
            {data?.by_day.map((d) => (
              <div key={d.day} className="flex items-center gap-3 text-sm">
                <span className="w-24 tabular-nums text-muted-foreground">{d.day}</span>
                <div className="h-3 flex-1 overflow-hidden rounded bg-muted">
                  <div className="h-full bg-primary" style={{ width: `${(d.minutes / max) * 100}%` }} />
                </div>
                <span className="w-32 text-right tabular-nums">
                  {d.minutes.toFixed(1)} min · {usd(d.cost_usd)}
                </span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">By agent</CardTitle>
          </CardHeader>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Agent</TableHead>
                <TableHead>Calls</TableHead>
                <TableHead>Minutes</TableHead>
                <TableHead>Cost</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data?.by_agent.map((a) => (
                <TableRow key={a.agent_id ?? "none"}>
                  <TableCell>{agentName(a.agent_id)}</TableCell>
                  <TableCell>{a.calls}</TableCell>
                  <TableCell>{a.minutes.toFixed(1)}</TableCell>
                  <TableCell>{usd(a.cost_usd)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      </div>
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
