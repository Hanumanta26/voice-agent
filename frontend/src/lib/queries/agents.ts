"use client";


import { api, unwrap, type Agent } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

/** All agents of an organization. Pass `undefined` outside an organization (the query then waits). */
export function useAgents(orgId: string | undefined) {
  return useAppQuery({
    queryKey: qk.agents.list(orgId ?? ""),
    enabled: !!orgId,
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId! } } })),
  });
}

export function useVoices() {
  return useAppQuery({queryKey:["agent-voices"], queryFn:async()=>unwrap(await api.GET("/v1/agent-templates/voices"))});
}

/** Agent name by id, with a fallback for agents that were deleted since. */
export function useAgentName(orgId: string | undefined): (id: string | null | undefined) => string {
  const { data } = useAgents(orgId);
  return (id) => (id && data?.find((a: Agent) => a.id === id)?.name) || "Deleted agent";
}

export function useAgent(orgId: string, agentId: string) {
  return useAppQuery({
    queryKey: qk.agents.detail(orgId, agentId),
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path: { org_id: orgId, agent_id: agentId } } })),
  });
}

export function useAgentVersions(orgId: string, agentId: string) {
  return useAppQuery({
    queryKey: qk.agents.versions(orgId, agentId),
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/agents/{agent_id}/versions", { params: { path: { org_id: orgId, agent_id: agentId } } }),
      ),
  });
}

export function useAgentTemplates() {
  return useAppQuery({ queryKey: qk.agents.templates, queryFn: async () => unwrap(await api.GET("/v1/agent-templates")) });
}
