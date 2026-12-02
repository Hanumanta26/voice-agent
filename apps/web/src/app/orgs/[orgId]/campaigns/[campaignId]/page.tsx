"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { canManageCampaigns } from "@/lib/hooks-campaigns";

const STATUSES = ["PENDING", "CALLING", "DONE", "EXHAUSTED", "DND", "SKIPPED"] as const;

export default function CampaignPage() {
  const orgId = useOrgId()!;
  const { campaignId } = useParams<{ campaignId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const canManage = canManageCampaigns(useMyRole(orgId));
  const [filter, setFilter] = useState<(typeof STATUSES)[number] | "">("");
  const path = { org_id: orgId, campaign_id: campaignId };

  const { data: campaign, error } = useQuery({
    queryKey: ["campaign", orgId, campaignId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/campaigns/{campaign_id}", { params: { path } })),
    refetchInterval: 3000, // live progress
  });
  const { data: contacts } = useQuery({
    queryKey: ["contacts", orgId, campaignId, filter],
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/campaigns/{campaign_id}/contacts", {
          params: { path, query: { status: filter || undefined, limit: 100 } },
        }),
      ),
    refetchInterval: 5000,
  });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["campaign", orgId, campaignId] });
    qc.invalidateQueries({ queryKey: ["contacts", orgId, campaignId] });
    qc.invalidateQueries({ queryKey: ["campaigns", orgId] });
  };

  const act = useMutation({
    mutationFn: async (action: "start" | "pause" | "cancel") => {
      const url = `/v1/orgs/{org_id}/campaigns/{campaign_id}/${action}` as const;
      return unwrap(await api.POST(url, { params: { path } }));
    },
    onSuccess: refresh,
    onError: (e) => toast.error(e.message),
  });

  const upload = useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/campaigns/{campaign_id}/contacts/import", {
          params: { path },
          body: { csv: await file.text() },
        }),
      ),
    onSuccess: (r) => {
      toast.success(`${r.added} added, ${r.duplicates} duplicate, ${r.dnd} on the do-not-call list`);
      r.rejected.slice(0, 3).forEach((m) => toast.error(m));
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/v1/orgs/{org_id}/campaigns/{campaign_id}", { params: { path } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["campaigns", orgId] });
      router.push(`/orgs/${orgId}/campaigns`);
    },
    onError: (e) => toast.error(e.message),
  });

  if (error) return <p className="text-sm text-muted-foreground">{error.message}</p>;
  if (!campaign) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const p = campaign.progress;
  const finished = p.done + p.exhausted + p.dnd + p.skipped;
  const pct = p.total ? Math.round((finished / p.total) * 100) : 0;
  const open = campaign.status === "DRAFT" || campaign.status === "PAUSED" || campaign.status === "RUNNING";

  return (
    <>
      <PageHeader
        title={campaign.name}
        description={`${campaign.status.toLowerCase()} · calls ${campaign.window_start}–${campaign.window_end} ${campaign.timezone} · ${campaign.max_concurrency} at once · ${campaign.max_attempts} attempts`}
        action={
          canManage && (
            <div className="flex gap-2">
              {(campaign.status === "DRAFT" || campaign.status === "PAUSED") && (
                <Button disabled={act.isPending} onClick={() => act.mutate("start")}>
                  {campaign.status === "PAUSED" ? "Resume" : "Start"}
                </Button>
              )}
              {campaign.status === "RUNNING" && (
                <Button variant="outline" disabled={act.isPending} onClick={() => act.mutate("pause")}>
                  Pause
                </Button>
              )}
              {open && (
                <Button
                  variant="outline"
                  disabled={act.isPending}
                  onClick={() => window.confirm("Cancel this campaign? Waiting contacts will not be called.") && act.mutate("cancel")}
                >
                  Cancel
                </Button>
              )}
              {campaign.status !== "RUNNING" && (
                <Button variant="outline" disabled={remove.isPending} onClick={() => window.confirm("Delete this campaign and its contacts?") && remove.mutate()}>
                  Delete
                </Button>
              )}
            </div>
          )
        }
      />
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Progress</CardTitle>
            <CardDescription>
              {finished} of {p.total} contacts finished ({pct}%). Updates every few seconds.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="h-2 overflow-hidden rounded-full bg-muted">
              <div className="h-full bg-primary transition-all" style={{ width: `${pct}%` }} />
            </div>
            <div className="flex flex-wrap gap-4 text-sm">
              <span>Waiting {p.pending}</span>
              <span>On a call {p.calling}</span>
              <span>Reached {p.done}</span>
              <span>Not reached {p.exhausted}</span>
              <span>Do not call {p.dnd}</span>
              <span>No consent {p.skipped}</span>
            </div>
          </CardContent>
        </Card>

        {canManage && open && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Add contacts</CardTitle>
              <CardDescription>
                Upload a CSV with a header row. A <code>phone</code> column is required (Indian mobiles). <code>name</code> and{" "}
                <code>consent</code> (yes/no) are special; every other column becomes a {"{variable}"} for the agent.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <input
                type="file"
                accept=".csv,text/csv"
                disabled={upload.isPending}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) upload.mutate(file);
                  e.target.value = "";
                }}
              />
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <CardTitle className="text-base">Contacts</CardTitle>
            <select
              aria-label="Filter by status"
              className="rounded-md border bg-background px-2 py-1 text-sm"
              value={filter}
              onChange={(e) => setFilter(e.target.value as typeof filter)}
            >
              <option value="">All</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.toLowerCase()}
                </option>
              ))}
            </select>
          </CardHeader>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Phone</TableHead>
                <TableHead>Name</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Attempts</TableHead>
                <TableHead>Last result</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {contacts?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-muted-foreground">
                    No contacts.
                  </TableCell>
                </TableRow>
              )}
              {contacts?.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>{c.phone}</TableCell>
                  <TableCell>{c.name || "—"}</TableCell>
                  <TableCell>
                    <Badge variant={c.status === "CALLING" ? "default" : "secondary"}>{c.status.toLowerCase()}</Badge>
                  </TableCell>
                  <TableCell>{c.attempts}</TableCell>
                  <TableCell>{c.last_result || "—"}</TableCell>
                  <TableCell>
                    {c.last_call_id && (
                      <Link href={`/orgs/${orgId}/calls/${c.last_call_id}`} className="text-sm underline">
                        Call
                      </Link>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      </div>
    </>
  );
}
