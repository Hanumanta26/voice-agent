"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";

const selectClass = "h-9 rounded-md border bg-background px-2 text-sm";

export default function NumbersPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canEdit = canBuildAgents(role);
  const qc = useQueryClient();
  const path = { org_id: orgId };

  const { data: numbers, isLoading } = useQuery({
    queryKey: ["numbers", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/phone-numbers", { params: { path } })),
  });
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path } })),
  });

  const setAgent = useMutation({
    mutationFn: async ({ id, agentId }: { id: string; agentId: string | null }) =>
      unwrap(
        await api.PATCH("/v1/orgs/{org_id}/phone-numbers/{number_id}", {
          params: { path: { ...path, number_id: id } },
          body: { inbound_agent_id: agentId },
        }),
      ),
    onSuccess: (n) => {
      toast.success(n.inbound_agent_id ? `${n.e164} now answered by the agent` : `Calls to ${n.e164} are now rejected`);
      qc.invalidateQueries({ queryKey: ["numbers", orgId] });
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <PageHeader
        title="Phone numbers"
        description="Numbers your callers can dial. Pick the agent that answers each one. Ask us for more numbers."
      />
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Number</TableHead>
              <TableHead>Label</TableHead>
              <TableHead>Answered by</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={3} className="text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            )}
            {numbers?.length === 0 && (
              <TableRow>
                <TableCell colSpan={3} className="text-muted-foreground">
                  No numbers yet. A platform admin assigns numbers to your organization.
                </TableCell>
              </TableRow>
            )}
            {numbers?.map((n) => (
              <TableRow key={n.id}>
                <TableCell className="font-mono">{n.e164}</TableCell>
                <TableCell>{n.label || "—"}</TableCell>
                <TableCell>
                  <select
                    aria-label={`Agent for ${n.e164}`}
                    className={selectClass}
                    disabled={!canEdit || setAgent.isPending}
                    value={n.inbound_agent_id ?? ""}
                    onChange={(e) => setAgent.mutate({ id: n.id, agentId: e.target.value || null })}
                  >
                    <option value="">Nobody (reject calls)</option>
                    {agents?.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
