"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";

export default function SettingsPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canSeeAudit = role === "OWNER" || role === "ADMIN";
  const qc = useQueryClient();

  const { data: org } = useQuery({
    queryKey: ["org", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });
  const setRetention = useMutation({
    mutationFn: async (retention_days: number) =>
      unwrap(await api.PUT("/v1/orgs/{org_id}/retention", { params: { path: { org_id: orgId } }, body: { retention_days } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["org", orgId] });
      toast.success("Retention saved");
    },
    onError: (e) => toast.error(e.message),
  });

  const { data: logs } = useQuery({
    queryKey: ["audit", orgId],
    enabled: canSeeAudit,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/audit-logs", { params: { path: { org_id: orgId }, query: { limit: 100 } } })),
  });

  return (
    <>
      <PageHeader title="Settings" description="Data retention and the audit log of changes." />
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="text-base">Data retention</CardTitle>
          <CardDescription>
            After this many days, call transcripts, recordings, extracted answers and full phone numbers are erased. The
            call itself, its length and its usage stay. Use 0 to keep everything until you delete it.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {canSeeAudit ? (
            <form
              key={org?.retention_days}
              className="flex items-end gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                const days = Number(new FormData(e.currentTarget).get("days"));
                if (days > 0 && !window.confirm(`Erase call content older than ${days} days? This cannot be undone.`)) return;
                setRetention.mutate(days);
              }}
            >
              <div className="space-y-1">
                <Label htmlFor="days">Keep call content for (days)</Label>
                <Input id="days" name="days" type="number" min={0} max={3650} defaultValue={org?.retention_days ?? 0} className="w-40" />
              </div>
              <Button type="submit" disabled={setRetention.isPending}>
                Save
              </Button>
            </form>
          ) : (
            <p className="text-sm">{org?.retention_days ? `${org.retention_days} days` : "Kept until deleted"}</p>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Audit log</CardTitle>
          <CardDescription>
            {canSeeAudit ? "The last 100 changes in this organization." : "Only owners and admins can see the audit log."}
          </CardDescription>
        </CardHeader>
        {canSeeAudit && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Target</TableHead>
                <TableHead>Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {logs?.map((l) => (
                <TableRow key={l.id}>
                  <TableCell className="whitespace-nowrap">{new Date(l.created_at).toLocaleString()}</TableCell>
                  <TableCell className="font-mono text-xs">{l.action}</TableCell>
                  <TableCell>{l.target}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {Object.keys(l.details).length ? JSON.stringify(l.details) : ""}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </>
  );
}
