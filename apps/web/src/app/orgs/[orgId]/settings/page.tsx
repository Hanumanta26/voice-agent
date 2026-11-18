"use client";

import { useQuery } from "@tanstack/react-query";

import { PageHeader } from "@/components/shell/app-shell";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";

export default function SettingsPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canSeeAudit = role === "OWNER" || role === "ADMIN";

  const { data: logs } = useQuery({
    queryKey: ["audit", orgId],
    enabled: canSeeAudit,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/audit-logs", { params: { path: { org_id: orgId }, query: { limit: 100 } } })),
  });

  return (
    <>
      <PageHeader title="Settings" description="Voice defaults, webhooks and data retention arrive in later phases." />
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
