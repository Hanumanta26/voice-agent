"use client";

import { keepPreviousData } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "@/lib/api/client";
import type { paths } from "@/lib/api/schema";
import { qk } from "@/lib/queries/keys";
import { liveWhile, REFRESH } from "@/lib/refresh";
import { useAppQuery } from "@/lib/queries/use-app-query";

// Filters as the API takes them (from the generated schema, so they cannot drift from the backend).
type Query<P extends keyof paths> = paths[P] extends { get: { parameters: { query?: infer Q } } } ? NonNullable<Q> : never;
export type AdminCallFilters = Query<"/v1/admin/calls">;
export type AdminOrgFilters = Query<"/v1/admin/orgs">;
export type AdminUserFilters = Query<"/v1/admin/users">;
export type AdminAuditFilters = Query<"/v1/admin/audit-logs">;
export type AdminAuthFilters = Query<"/v1/admin/auth-events">;
export type AdminQualityFilters = Query<"/v1/admin/quality">;

/** Drop empty filters ("" / null / undefined), so "All" sends nothing and shares one cache entry. */
function compact<T extends Record<string, unknown>>(filters: T): T {
  return Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== "" && v != null)) as T;
}

// --- monitoring ---------------------------------------------------------------------------------------

export function useAdminOverview() {
  return useAppQuery({
    queryKey: qk.admin.overview,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/overview")),
  });
}

export function useAdminHealth() {
  return useAppQuery({
    queryKey: qk.admin.health,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/health")),
  });
}

/** Every running call. `poll` sets how often: LIVE on the Live calls page, ACTIVE for the sidebar badge. */
export function useAdminLiveCalls({ enabled = true, poll = REFRESH.LIVE }: { enabled?: boolean; poll?: number } = {}) {
  return useAppQuery({
    queryKey: qk.admin.liveCalls,
    enabled,
    refetchInterval: poll,
    queryFn: async () => unwrap(await api.GET("/v1/admin/live-calls")),
  });
}

export function useAdminCalls(filters: AdminCallFilters) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.calls(query),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/calls", { params: { query } })),
  });
}

export function useAdminQuality(filters: AdminQualityFilters) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.quality(query),
    refetchInterval: REFRESH.LIST,
    queryFn: async () => unwrap(await api.GET("/v1/admin/quality", { params: { query } })),
  });
}

// --- organizations ------------------------------------------------------------------------------------

/** Organizations with their stats. No filters = every live organization (also used by the org pickers). */
export function useAdminOrgs(filters: AdminOrgFilters = {}, { enabled = true }: { enabled?: boolean } = {}) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.orgs(query),
    enabled,
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH.LIST,
    queryFn: async () => unwrap(await api.GET("/v1/admin/orgs", { params: { query } })),
  });
}

export function useAdminOrg(orgId: string) {
  return useAppQuery({
    queryKey: qk.admin.org(orgId),
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });
}

// --- users --------------------------------------------------------------------------------------------

export function useAdminUsers(filters: AdminUserFilters) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.users(query),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH.LIST,
    queryFn: async () => unwrap(await api.GET("/v1/admin/users", { params: { query } })),
  });
}

/** One user with sign-ins and recent actions. `null` = no user open. */
export function useAdminUser(userId: string | null) {
  return useAppQuery({
    queryKey: qk.admin.user(userId ?? ""),
    enabled: !!userId,
    queryFn: async () => unwrap(await api.GET("/v1/admin/users/{user_id}", { params: { path: { user_id: userId! } } })),
  });
}

// --- audit --------------------------------------------------------------------------------------------

export function useAdminAudit(filters: AdminAuditFilters) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.audit(query),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/audit-logs", { params: { query } })),
  });
}

export function useAdminAuthEvents(filters: AdminAuthFilters) {
  const query = compact(filters);
  return useAppQuery({
    queryKey: qk.admin.authEvents(query),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH.ACTIVE,
    queryFn: async () => unwrap(await api.GET("/v1/admin/auth-events", { params: { query } })),
  });
}

// --- campaigns ----------------------------------------------------------------------------------------

/** Campaigns across organizations; "" = every status. Refreshes fast while any is dialling. */
export function useAdminCampaigns(status: Schemas["CampaignStatus"] | "") {
  return useAppQuery({
    queryKey: qk.admin.campaigns(status),
    refetchInterval: liveWhile<Schemas["AdminCampaign"]>((c) => c.status === "RUNNING"),
    queryFn: async () => unwrap(await api.GET("/v1/admin/campaigns", { params: { query: status ? { status } : {} } })),
  });
}
