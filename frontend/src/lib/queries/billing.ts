"use client";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

/** The org's balance, prices and recent charges. */
export function useBilling(orgId: string) {
  return useAppQuery({
    queryKey: qk.billing.detail(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/billing", { params: { path: { org_id: orgId } } })),
  });
}

/** The org's own SIP lines (bring your own carrier). */
export function useSipTrunks(orgId: string, enabled = true) {
  return useAppQuery({
    queryKey: qk.trunks.list(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/sip-trunks", { params: { path: { org_id: orgId } } })),
    enabled,
  });
}

/** Platform admins: the price list. */
export function useAdminRates() {
  return useAppQuery({ queryKey: qk.admin.rates, queryFn: async () => unwrap(await api.GET("/v1/admin/rates")) });
}

/** Platform admins: one org's balance and charges. */
export function useAdminOrgBilling(orgId: string) {
  return useAppQuery({
    queryKey: qk.admin.orgBilling(orgId),
    queryFn: async () =>
      unwrap(await api.GET("/v1/admin/orgs/{org_id}/billing", { params: { path: { org_id: orgId } } })),
  });
}
