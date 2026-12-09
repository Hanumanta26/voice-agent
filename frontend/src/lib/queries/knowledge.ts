"use client";


import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

export function useKnowledgeBases(orgId: string, enabled = true) {
  return useAppQuery({
    enabled,
    queryKey: qk.knowledge.list(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/knowledge-bases", { params: { path: { org_id: orgId } } })),
  });
}
