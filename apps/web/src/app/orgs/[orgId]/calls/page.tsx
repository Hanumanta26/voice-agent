"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { PageHeader } from "@/components/shell/app-shell";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound", INBOUND: "Inbound" };

export default function CallsPage() {
  const orgId = useOrgId()!;
  const { data: calls, isLoading } = useQuery({
    queryKey: ["calls", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId } } })),
  });
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId } } })),
  });
  const agentName = (id: string | null) => agents?.find((a) => a.id === id)?.name ?? "—";

  return (
    <>
      <PageHeader title="Calls" description="Every call with its status, length and transcript. Newest first." />
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Started</TableHead>
              <TableHead>Agent</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Length</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={5} className="text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            )}
            {calls?.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-muted-foreground">
                  No calls yet. Start a test call from an agent&apos;s page.
                </TableCell>
              </TableRow>
            )}
            {calls?.map((c) => (
              <TableRow key={c.id}>
                <TableCell>
                  <Link href={`/orgs/${orgId}/calls/${c.id}`} className="font-medium hover:underline">
                    {new Date(c.created_at).toLocaleString()}
                  </Link>
                </TableCell>
                <TableCell>{agentName(c.agent_id)}</TableCell>
                <TableCell>
                  {DIRECTION[c.direction] ?? c.direction}
                  {c.to_number && <span className="text-muted-foreground"> · {c.to_number}</span>}
                </TableCell>
                <TableCell>{formatDuration(c.duration_s)}</TableCell>
                <TableCell>
                  <CallStatusBadge status={c.status} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
