"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";

import { PageHeader } from "@/components/shell/app-shell";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { LANGUAGES, api, unwrap } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";

export default function AgentsPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canBuild = canBuildAgents(role);

  const { data: agents, isLoading } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId } } })),
  });

  return (
    <>
      <PageHeader
        title="Agents"
        description="Each agent is a prompt, a language and a voice. Test it in the browser before it takes real calls."
        action={
          canBuild && (
            <Link href={`/orgs/${orgId}/agents/new`} className={buttonVariants()}>
              <Plus className="size-4" /> New agent
            </Link>
          )
        }
      />
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Language</TableHead>
              <TableHead>Version</TableHead>
              <TableHead>Created</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={4} className="text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            )}
            {agents?.length === 0 && (
              <TableRow>
                <TableCell colSpan={4} className="text-muted-foreground">
                  No agents yet.{canBuild && " Create one to start a test call."}
                </TableCell>
              </TableRow>
            )}
            {agents?.map((a) => (
              <TableRow key={a.id}>
                <TableCell>
                  <Link href={`/orgs/${orgId}/agents/${a.id}`} className="font-medium hover:underline">
                    {a.name}
                  </Link>
                </TableCell>
                <TableCell>
                  {LANGUAGES.find((l) => l.value === a.current_version?.language)?.label ?? a.current_version?.language}
                </TableCell>
                <TableCell>v{a.current_version?.version ?? "—"}</TableCell>
                <TableCell>{new Date(a.created_at).toLocaleDateString()}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
