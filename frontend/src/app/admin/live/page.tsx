"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PhoneOff, Radio } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { UpdatedAt, useReasonPrompt } from "@/components/admin/admin-ui";
import { Meter } from "@/components/admin/charts";
import { DIRECTION } from "@/components/admin/labels";
import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { parseDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAdminLiveCalls } from "@/lib/queries/admin";
import { qk } from "@/lib/queries/keys";

const FLAGS: Record<string, string> = { stuck_in_queue: "Agent never joined", long_call: "Over 30 min" };

/** The current time, ticking every second so durations move between refreshes. 0 until mounted:
 * reading the clock during render would make the prerender time-dependent. */
function useNow(): number {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const id = setInterval(tick, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, []);
  return now;
}

export default function LiveCallsPage() {
  const qc = useQueryClient();
  const now = useNow();
  const [dialog, ask] = useReasonPrompt();
  const { data, isLoading, dataUpdatedAt } = useAdminLiveCalls();

  const hangup = useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      unwrap(await api.POST("/v1/admin/calls/{call_id}/hangup", { params: { path: { call_id: id } }, body: { reason } })),
    onSuccess: () => {
      toast.success("Call ended");
      qc.invalidateQueries({ queryKey: qk.admin.all });
    },
    onError: (e) => toast.error(e.message),
  });

  async function onHangup(c: Schemas["AdminCall"]) {
    const reason = await ask({
      title: "End this call now?",
      description: `${c.org_name} · ${c.agent_name ?? "agent"} · ${DIRECTION[c.direction]}. Everyone is removed from the call, including the person on the phone.`,
      action: "End call",
      destructive: true,
    });
    if (reason) hangup.mutate({ id: c.id, reason });
  }

  const since = (c: Schemas["AdminCall"]) => (now ? (now - parseDate(c.started_at ?? c.created_at).getTime()) / 1000 : null);
  const used = data?.calls.length ?? 0;

  return (
    <>
      {dialog}
      <PageHeader
        title="Live calls"
        description="Every call that has not ended yet, across all organizations. Phone numbers show their last 4 digits only."
        action={<UpdatedAt at={dataUpdatedAt} every="5 s" />}
      />

      {isLoading || !data ? (
        <Skeleton className="h-64 rounded-xl" />
      ) : (
        <div className="grid gap-6 2xl:grid-cols-[minmax(0,1fr)_20rem]">
          <Card className="overflow-hidden p-0">
            {data.calls.length === 0 ? (
              <div className="p-6">
                <EmptyState icon={Radio} title="No calls running" description="Calls show up here the moment they are queued, and leave when they end." />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/40 hover:bg-muted/40">
                    <TableHead className="pl-4">Organization · agent</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Number</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">For</TableHead>
                    <TableHead className="w-28 pr-4" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.calls.map((c) => (
                    <TableRow key={c.id} className={cn((c.flags ?? []).length > 0 && "bg-warning/[0.06]")}>
                      <TableCell className="pl-4">
                        <Link href={`/admin/orgs/${c.org_id}`} className="font-medium hover:text-primary">
                          {c.org_name}
                        </Link>
                        <div className="text-xs text-muted-foreground">{c.agent_name ?? "Deleted agent"}</div>
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {DIRECTION[c.direction]}
                        {c.campaign_id && <div className="text-xs">Campaign</div>}
                      </TableCell>
                      <TableCell className="font-mono text-xs">{c.direction === "INBOUND" ? c.from_number : c.to_number ?? "—"}</TableCell>
                      <TableCell>
                        <CallStatusBadge status={c.status} />
                        {(c.flags ?? []).map((f) => (
                          <div key={f} className="mt-1 text-xs font-medium text-warning">
                            {FLAGS[f] ?? f}
                          </div>
                        ))}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatDuration(since(c))}</TableCell>
                      <TableCell className="pr-4 text-right">
                        <div className="flex justify-end gap-1.5">
                          <Button
                            variant="ghost"
                            size="sm"
                            nativeButton={false}
                            render={<Link href={`/orgs/${c.org_id}/calls/${c.id}`} />}
                          >
                            Open
                          </Button>
                          <Button variant="destructive" size="icon-sm" aria-label="End call" disabled={hangup.isPending} onClick={() => onHangup(c)}>
                            <PhoneOff />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Card>

          <div className="grid h-fit gap-6 md:grid-cols-2 2xl:grid-cols-1">
            <Card className="h-fit">
              <CardHeader>
                <CardTitle className="font-heading text-base">Platform lines</CardTitle>
              </CardHeader>
              <CardContent>
                <Meter value={used} max={data.capacity} label="Calls running against all active organizations' phone lines" />
                <p className="mt-2 text-xs text-muted-foreground">Sum of every active organization&apos;s concurrent call limit.</p>
              </CardContent>
            </Card>
            <Card className="h-fit">
              <CardHeader>
                <CardTitle className="font-heading text-base">Lines per organization</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {data.load.length === 0 && <p className="text-sm text-muted-foreground">Nobody is on a call.</p>}
                {data.load.map((l) => (
                  <div key={l.org_id}>
                    <Link href={`/admin/orgs/${l.org_id}`} className="mb-1 block truncate text-sm font-medium hover:text-primary">
                      {l.name}
                    </Link>
                    <Meter value={l.live} max={l.limit} label={`${l.name}: calls running against its limit`} />
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
