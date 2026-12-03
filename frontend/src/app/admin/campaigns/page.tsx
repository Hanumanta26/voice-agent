"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Megaphone, Pause, Play } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { useReasonPrompt } from "@/components/admin/admin-ui";
import { CAMPAIGN_STATUS } from "@/components/admin/labels";
import { StatusPill } from "@/components/calls/call-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { TimeAgo } from "@/components/ui/time-ago";
import { num } from "@/lib/format";
import { useAdminCampaigns } from "@/lib/queries/admin";
import { qk } from "@/lib/queries/keys";

type Status = "" | "RUNNING" | "PAUSED" | "DRAFT" | "COMPLETED";

/** Campaigns across all organizations, with an emergency brake. */
export default function AdminCampaignsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<Status>("RUNNING");
  const [dialog, ask] = useReasonPrompt();
  const { data, isLoading } = useAdminCampaigns(status);
  const act = useMutation({
    mutationFn: async ({ id, action, reason }: { id: string; action: "pause" | "resume"; reason: string }) => {
      const opts = { params: { path: { campaign_id: id } }, body: { reason } };
      return action === "pause"
        ? unwrap(await api.POST("/v1/admin/campaigns/{campaign_id}/pause", opts))
        : unwrap(await api.POST("/v1/admin/campaigns/{campaign_id}/resume", opts));
    },
    onSuccess: (_, v) => {
      toast.success(v.action === "pause" ? "Campaign paused" : "Campaign resumed");
      qc.invalidateQueries({ queryKey: qk.admin.all });
    },
    onError: (e) => toast.error(e.message),
  });

  async function onAction(c: Schemas["AdminCampaign"], action: "pause" | "resume") {
    const reason = await ask({
      title: action === "pause" ? `Pause "${c.name}"?` : `Resume "${c.name}"?`,
      description:
        action === "pause"
          ? `${c.org_name} stops dialling at once. Calls already running finish normally. The organization can resume it.`
          : `${c.org_name} starts dialling the remaining ${c.pending} contacts again, within its calling window.`,
      action: action === "pause" ? "Pause campaign" : "Resume campaign",
      destructive: action === "pause",
    });
    if (reason) act.mutate({ id: c.id, action, reason });
  }

  return (
    <>
      {dialog}
      <PageHeader title="Campaigns" description="Outbound campaigns across all organizations. Pause one at once if it misbehaves or the carrier has trouble." />
      <Segmented
        label="Show"
        className="mb-4"
        value={status}
        onChange={setStatus}
        options={[
          { value: "RUNNING", label: "Running" },
          { value: "PAUSED", label: "Paused" },
          { value: "DRAFT", label: "Draft" },
          { value: "COMPLETED", label: "Completed" },
          { value: "", label: "All" },
        ]}
      />
      <Card className="overflow-hidden p-0">
        {isLoading || !data ? (
          <Skeleton className="m-4 h-48" />
        ) : data.length === 0 ? (
          <div className="p-6">
            <EmptyState icon={Megaphone} title="No campaigns here" description="Campaigns that organizations create show up in this list." />
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40 hover:bg-muted/40">
                <TableHead className="pl-4">Campaign</TableHead>
                <TableHead>Organization</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="w-56">Progress</TableHead>
                <TableHead>Started</TableHead>
                <TableHead className="w-32 pr-4" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((c) => {
                const done = c.total ? c.done / c.total : 0;
                return (
                  <TableRow key={c.id}>
                    <TableCell className="pl-4">
                      <Link href={`/orgs/${c.org_id}/campaigns/${c.id}`} className="font-medium hover:text-primary">
                        {c.name}
                      </Link>
                      <div className="text-xs text-muted-foreground">{c.agent_name ?? "Deleted agent"}</div>
                    </TableCell>
                    <TableCell>
                      <Link href={`/admin/orgs/${c.org_id}`} className="hover:text-primary">
                        {c.org_name}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <StatusPill tone={CAMPAIGN_STATUS[c.status].tone} live={c.status === "RUNNING"}>
                        {CAMPAIGN_STATUS[c.status].label}
                      </StatusPill>
                    </TableCell>
                    <TableCell>
                      <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={Math.round(done * 100)} aria-valuemin={0} aria-valuemax={100}>
                        <div className="h-full rounded-full bg-primary" style={{ width: `${done * 100}%` }} />
                      </div>
                      <div className="mt-1 text-xs text-muted-foreground tabular-nums">
                        {num(c.done)} of {num(c.total)} contacts done · {num(c.pending)} left
                      </div>
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-muted-foreground">{c.started_at ? <TimeAgo date={c.started_at} /> : "Not yet"}</TableCell>
                    <TableCell className="pr-4 text-right">
                      {c.status === "RUNNING" && (
                        <Button variant="destructive" size="sm" disabled={act.isPending} onClick={() => onAction(c, "pause")}>
                          <Pause /> Pause
                        </Button>
                      )}
                      {c.status === "PAUSED" && (
                        <Button variant="outline" size="sm" disabled={act.isPending} onClick={() => onAction(c, "resume")}>
                          <Play /> Resume
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Card>
    </>
  );
}
