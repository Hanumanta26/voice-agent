"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";

import { StatTile, ValueColumns } from "@/components/charts/stats";
import { PageHeader } from "@/components/shell/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const usd = (n: number) => `$${n.toFixed(2)}`;
const PERIODS = [7, 30, 90] as const;

function downloadCsv(filename: string, rows: (string | number)[][]) {
  const text = rows.map((r) => r.map((v) => (/[",\n]/.test(String(v)) ? `"${String(v).replaceAll('"', '""')}"` : v)).join(",")).join("\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export default function UsagePage() {
  const orgId = useOrgId()!;
  const [days, setDays] = useState<number>(30);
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

  const t = data?.totals;
  const parts = t
    ? [
        { label: "Speech to text", value: t.stt_usd, className: "bg-chart-4" },
        { label: "AI model", value: t.llm_usd, className: "bg-chart-1" },
        { label: "Voice", value: t.tts_usd, className: "bg-chart-2" },
        { label: "Phone line", value: t.telephony_usd, className: "bg-chart-3" },
      ]
    : [];
  const partsTotal = Math.max(1e-9, parts.reduce((n, p) => n + p.value, 0));
  const agentRows = [...(data?.by_agent ?? [])].sort((a, b) => b.cost_usd - a.cost_usd);
  const maxAgentCost = Math.max(1e-9, ...agentRows.map((a) => a.cost_usd));

  function exportCsv() {
    if (!data) return;
    downloadCsv(`usage-last-${days}-days.csv`, [
      ["day", "calls", "minutes", "cost_usd"],
      ...data.by_day.map((d) => [d.day, d.calls, d.minutes, d.cost_usd]),
      [],
      ["agent", "calls", "minutes", "cost_usd"],
      ...agentRows.map((a) => [agentName(a.agent_id), a.calls, a.minutes, a.cost_usd]),
    ]);
  }

  return (
    <>
      <PageHeader
        title="Usage"
        description="Connected minutes and estimated cost. Minutes are rounded up to 6 seconds; costs are estimates from our per-minute rates."
        action={
          <div className="flex items-center gap-2">
            <Segmented
              role="radiogroup"
              label="Period"
              value={days}
              onChange={setDays}
              options={PERIODS.map((p) => ({ value: p, label: `${p} days` }))}
            />
            <Button variant="outline" onClick={exportCsv} disabled={!data}>
              <Download /> Export CSV
            </Button>
          </div>
        }
      />

      {error && (
        <Alert variant="destructive" className="mb-6">
          <AlertTitle>Could not load usage</AlertTitle>
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}

      <div className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-3">
          {t ? (
            <>
              <StatTile label="Calls" value={t.calls} hint={`last ${days} days`} />
              <StatTile label="Minutes" value={t.minutes.toFixed(1)} hint={t.calls ? `${(t.minutes / t.calls).toFixed(1)} min per call` : undefined} />
              <StatTile
                label="Estimated cost"
                value={usd(t.cost_usd)}
                hint={t.minutes ? `${usd(t.cost_usd / t.minutes)} per minute` : undefined}
              />
            </>
          ) : (
            Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-[104px] rounded-xl" />)
          )}
        </div>

        <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Card>
            <CardHeader>
              <CardTitle className="font-heading text-base">Minutes per day</CardTitle>
              <CardDescription>Hover a column for the day&apos;s calls and cost.</CardDescription>
            </CardHeader>
            <CardContent>
              {data ? (
                <ValueColumns
                  days={days}
                  label={`Minutes per day for the last ${days} days`}
                  format={(v) => `${v.toFixed(1)} min`}
                  data={data.by_day.map((d) => ({ day: d.day, value: d.minutes, note: `${d.calls} calls, ${usd(d.cost_usd)}` }))}
                />
              ) : (
                <Skeleton className="h-48" />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="font-heading text-base">Where the cost goes</CardTitle>
              <CardDescription>Share of the estimated cost for this period.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {t ? (
                <>
                  <div className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-muted" role="img" aria-label="Cost split by part">
                    {parts.map((p) =>
                      p.value > 0 ? (
                        <div key={p.label} className={cn("h-full", p.className)} style={{ width: `${(p.value / partsTotal) * 100}%` }} />
                      ) : null,
                    )}
                  </div>
                  <ul className="space-y-2.5 text-sm">
                    {parts.map((p) => (
                      <li key={p.label} className="flex items-center gap-2.5">
                        <span className={cn("size-2.5 rounded-sm", p.className)} />
                        <span className="flex-1 text-muted-foreground">{p.label}</span>
                        <span className="font-medium tabular-nums">{usd(p.value)}</span>
                        <span className="w-10 text-right text-xs text-muted-foreground tabular-nums">
                          {t.cost_usd ? `${Math.round((p.value / partsTotal) * 100)}%` : "—"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <Skeleton className="h-32" />
              )}
            </CardContent>
          </Card>
        </div>

        <Card className="overflow-hidden p-0">
          <CardHeader className="border-b px-4 py-4">
            <CardTitle className="font-heading text-base">By agent</CardTitle>
          </CardHeader>
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40 hover:bg-muted/40">
                <TableHead className="pl-4">Agent</TableHead>
                <TableHead className="text-right">Calls</TableHead>
                <TableHead className="text-right">Minutes</TableHead>
                <TableHead className="hidden w-1/3 sm:table-cell">Share of cost</TableHead>
                <TableHead className="pr-4 text-right">Cost</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {agentRows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="py-8 text-center text-sm text-muted-foreground">
                    No calls in this period.
                  </TableCell>
                </TableRow>
              )}
              {agentRows.map((a) => (
                <TableRow key={a.agent_id ?? "none"}>
                  <TableCell className="pl-4 font-medium">{agentName(a.agent_id)}</TableCell>
                  <TableCell className="text-right tabular-nums">{a.calls}</TableCell>
                  <TableCell className="text-right tabular-nums">{a.minutes.toFixed(1)}</TableCell>
                  <TableCell className="hidden sm:table-cell">
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-primary" style={{ width: `${(a.cost_usd / maxAgentCost) * 100}%` }} />
                    </div>
                  </TableCell>
                  <TableCell className="pr-4 text-right font-medium tabular-nums">{usd(a.cost_usd)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      </div>
    </>
  );
}
