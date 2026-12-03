"use client";


import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { REFRESH } from "@/lib/refresh";
import { useAppQuery } from "@/lib/queries/use-app-query";

/** API keys (owners, admins and developers only, hence `enabled`). */
export function useApiKeys(orgId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useAppQuery({
    queryKey: qk.developers.apiKeys(orgId),
    enabled,
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/api-keys", { params: { path: { org_id: orgId } } })),
  });
}

export function useWebhooks(orgId: string) {
  return useAppQuery({
    queryKey: qk.developers.webhooks(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/webhooks", { params: { path: { org_id: orgId } } })),
  });
}

/** The last 20 webhook deliveries; refreshes fast while any is still being retried. */
export function useDeliveries(orgId: string) {
  return useAppQuery({
    queryKey: qk.developers.deliveries(orgId),
    refetchInterval: (q) => (q.state.data?.some((d) => d.status === "PENDING") ? REFRESH.LIVE : REFRESH.ACTIVE),
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/webhooks/deliveries", { params: { path: { org_id: orgId }, query: { limit: 20 } } })),
  });
}

/** One delivery with its payload and response. `null` = nothing open. */
export function useDelivery(orgId: string, deliveryId: string | null) {
  return useAppQuery({
    queryKey: qk.developers.delivery(orgId, deliveryId ?? ""),
    enabled: !!deliveryId,
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/webhooks/deliveries/{delivery_id}", {
          params: { path: { org_id: orgId, delivery_id: deliveryId! } },
        }),
      ),
  });
}
