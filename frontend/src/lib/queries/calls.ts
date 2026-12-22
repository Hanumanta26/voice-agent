"use client";


import { LIVE_STATUSES } from "@/components/calls/call-status";
import { api, unwrap, type Call } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { liveWhile, REFRESH } from "@/lib/refresh";
import { useAppQuery } from "@/lib/queries/use-app-query";

// Call lists refresh fast while any call in them is still running, so statuses move on their own.
const whileLive = liveWhile<Call>((c) => LIVE_STATUSES.has(c.status));

/** The organization's recent calls (up to 500), for the call log and per-agent / per-number stats. */
export function useCalls(orgId: string, agent?: string) {
  return useAppQuery({
    queryKey: qk.calls.list(orgId, agent),
    refetchInterval: whileLive,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { limit: 500, agent_id: agent } } })),
  });
}

/** The last 50 calls, for the dashboard. */
export function useRecentCalls(orgId: string, agent?: string) {
  return useAppQuery({
    queryKey: qk.calls.recent(orgId, agent),
    refetchInterval: whileLive,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { limit: 50, agent_id: agent } } })),
  });
}

/** How many calls are running now, for the sidebar badge. Pass `undefined` outside an organization. */
export function useLiveCallCount(orgId: string | undefined): number {
  const { data } = useAppQuery({
    queryKey: qk.calls.liveCount(orgId ?? ""),
    enabled: !!orgId,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId! }, query: { limit: 50 } } })),
  });
  return data?.filter((c) => LIVE_STATUSES.has(c.status)).length ?? 0;
}

export function useAgentCalls(orgId: string, agentId: string, limit = 8) {
  return useAppQuery({
    queryKey: qk.calls.byAgent(orgId, agentId),
    refetchInterval: whileLive,
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { agent_id: agentId, limit } } }),
      ),
  });
}

/** One call with its transcript. Refreshes every 2 s while it runs, then until the post-call analysis is in. */
export function useCall(orgId: string, callId: string) {
  return useAppQuery({
    queryKey: qk.calls.detail(orgId, callId),
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls/{call_id}", { params: { path: { org_id: orgId, call_id: callId } } })),
    refetchInterval: (q) =>
      q.state.data && (LIVE_STATUSES.has(q.state.data.status) || !q.state.data.analyzed_at) ? 2000 : false,
  });
}

/** Dashboard numbers for the last `days` days. */
export function useCallAnalytics(orgId: string, days: number, agent?: string) {
  return useAppQuery({
    queryKey: qk.calls.analytics(orgId, days, agent),
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls/analytics/summary", { params: { path: { org_id: orgId }, query: { days, agent_id: agent } } })),
  });
}
