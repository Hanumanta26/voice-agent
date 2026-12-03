"use client";


import { api, unwrap, type Campaign, type Schemas } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { liveWhile, REFRESH } from "@/lib/refresh";
import { useAppQuery } from "@/lib/queries/use-app-query";

export function useCampaigns(orgId: string) {
  return useAppQuery({
    queryKey: qk.campaigns.list(orgId),
    refetchInterval: liveWhile<Campaign>((c) => c.status === "RUNNING"),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/campaigns", { params: { path: { org_id: orgId } } })),
  });
}

/** One campaign with its progress; refreshes fast while it is dialling. */
export function useCampaign(orgId: string, campaignId: string) {
  return useAppQuery({
    queryKey: qk.campaigns.detail(orgId, campaignId),
    refetchInterval: (q) => (q.state.data?.status === "RUNNING" ? REFRESH.LIVE : REFRESH.ACTIVE),
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/campaigns/{campaign_id}", {
          params: { path: { org_id: orgId, campaign_id: campaignId } },
        }),
      ),
  });
}

/** The first 100 contacts of a campaign, optionally with one status. `running` makes it refresh fast. */
export function useContacts(
  orgId: string,
  campaignId: string,
  status: Schemas["ContactStatus"] | "",
  { running = false }: { running?: boolean } = {},
) {
  return useAppQuery({
    queryKey: qk.campaigns.contactsFiltered(orgId, campaignId, status),
    refetchInterval: running ? REFRESH.LIVE : REFRESH.ACTIVE,
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/campaigns/{campaign_id}/contacts", {
          params: { path: { org_id: orgId, campaign_id: campaignId }, query: { status: status || undefined, limit: 100 } },
        }),
      ),
  });
}

/** The organization's do-not-call list. */
export function useDnd(orgId: string) {
  return useAppQuery({
    queryKey: qk.campaigns.dnd(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/dnd", { params: { path: { org_id: orgId } } })),
  });
}
