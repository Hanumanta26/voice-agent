"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";

import { AgentForm, type AgentFormValues } from "@/components/agents/agent-form";
import { PhoneCall } from "@/components/agents/phone-call";
import { TestCall } from "@/components/agents/test-call";
import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";

export default function AgentPage() {
  const orgId = useOrgId()!;
  const { agentId } = useParams<{ agentId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const role = useMyRole(orgId);
  const canBuild = canBuildAgents(role);
  const path = { org_id: orgId, agent_id: agentId };

  const { data: agent, error } = useQuery({
    queryKey: ["agent", orgId, agentId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path } })),
  });
  const { data: calls } = useQuery({
    queryKey: ["calls", orgId, { agentId }],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { agent_id: agentId, limit: 10 } } })),
  });

  const { data: versions } = useQuery({
    queryKey: ["agent-versions", orgId, agentId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents/{agent_id}/versions", { params: { path } })),
  });

  const activate = useMutation({
    mutationFn: async (versionId: string) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/versions/{version_id}/activate", {
          params: { path: { ...path, version_id: versionId } },
        }),
      ),
    onSuccess: (a) => {
      toast.success(`Version ${a.current_version?.version} is live`);
      qc.invalidateQueries({ queryKey: ["agent", orgId, agentId] });
      qc.invalidateQueries({ queryKey: ["agents", orgId] });
    },
    onError: (e) => toast.error(e.message),
  });

  const save = useMutation({
    mutationFn: async ({ name, config }: AgentFormValues) => {
      if (agent && name !== agent.name) {
        unwrap(await api.PATCH("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path }, body: { name } }));
      }
      return unwrap(await api.PUT("/v1/orgs/{org_id}/agents/{agent_id}/config", { params: { path }, body: config }));
    },
    onSuccess: (v) => {
      toast.success(`Saved as version ${v.version}`);
      qc.invalidateQueries({ queryKey: ["agent", orgId, agentId] });
      qc.invalidateQueries({ queryKey: ["agent-versions", orgId, agentId] });
      qc.invalidateQueries({ queryKey: ["agents", orgId] });
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["agents", orgId] });
      toast.success("Agent deleted");
      router.push(`/orgs/${orgId}/agents`);
    },
    onError: (e) => toast.error(e.message),
  });

  if (error) return <p className="text-sm text-muted-foreground">{error.message}</p>;
  if (!agent) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <>
      <PageHeader
        title={agent.name}
        description={agent.current_version ? `Live version: v${agent.current_version.version}` : "No config saved yet"}
        action={
          canBuild && (
            <Button
              variant="outline"
              disabled={remove.isPending}
              onClick={() => window.confirm(`Delete "${agent.name}"? Past calls are kept.`) && remove.mutate()}
            >
              Delete
            </Button>
          )
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <AgentForm
          key={agent.current_version?.id}
          initialName={agent.name}
          initial={agent.current_version}
          submitLabel="Save new version"
          pending={save.isPending}
          readOnly={!canBuild}
          onSubmit={(v) => save.mutate(v)}
        />
        <div className="space-y-6">
          {canBuild && <TestCall orgId={orgId} agentId={agent.id} disabled={!agent.current_version} />}
          {canBuild && <PhoneCall orgId={orgId} agentId={agent.id} disabled={!agent.current_version} />}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Versions</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 text-sm">
              {versions?.map((v) => {
                const live = v.id === agent.current_version?.id;
                return (
                  <div key={v.id} className="flex items-center justify-between rounded-md px-2 py-1">
                    <span>
                      v{v.version} · {v.mode === "FLOW" ? "flow" : "prompt"} · {new Date(v.created_at).toLocaleDateString()}
                    </span>
                    {live ? (
                      <span className="text-xs font-medium text-green-600">Live</span>
                    ) : (
                      canBuild && (
                        <Button size="sm" variant="outline" disabled={activate.isPending} onClick={() => activate.mutate(v.id)}>
                          Make live
                        </Button>
                      )
                    )}
                  </div>
                );
              })}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Recent calls</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {calls?.length === 0 && <p className="text-muted-foreground">No calls yet.</p>}
              {calls?.map((c) => (
                <Link
                  key={c.id}
                  href={`/orgs/${orgId}/calls/${c.id}`}
                  className="flex items-center justify-between rounded-md px-2 py-1 hover:bg-muted"
                >
                  <span>{new Date(c.created_at).toLocaleString()}</span>
                  <span className="flex items-center gap-2">
                    {formatDuration(c.duration_s)} <CallStatusBadge status={c.status} />
                  </span>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
