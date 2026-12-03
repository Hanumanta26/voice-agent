"use client";


import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

/** Organizations the signed-in user can open (every organization for platform admins). */
export function useOrgs() {
  return useAppQuery({ queryKey: qk.orgs, queryFn: async () => unwrap(await api.GET("/v1/orgs")) });
}

export function useOrg(orgId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useAppQuery({
    queryKey: qk.org.detail(orgId),
    enabled: enabled && !!orgId,
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });
}

export function useMembers(orgId: string) {
  return useAppQuery({
    queryKey: qk.org.members(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/members", { params: { path: { org_id: orgId } } })),
  });
}

/** The organization's own audit log (owners and admins only, hence `enabled`). */
export function useOrgAudit(orgId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useAppQuery({
    queryKey: qk.org.audit(orgId),
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/audit-logs", { params: { path: { org_id: orgId }, query: { limit: 100 } } })),
  });
}

export function useUsage(orgId: string, days: number) {
  return useAppQuery({
    queryKey: qk.org.usage(orgId, days),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/usage", { params: { path: { org_id: orgId }, query: { days } } })),
  });
}
