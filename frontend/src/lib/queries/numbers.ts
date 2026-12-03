"use client";


import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

/** Phone numbers assigned to an organization. */
export function useOrgNumbers(orgId: string) {
  return useAppQuery({
    queryKey: qk.numbers.list(orgId),
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/phone-numbers", { params: { path: { org_id: orgId } } })),
  });
}

/** Platform admins: the whole pool of numbers and who has each one. */
export function useNumberPool() {
  return useAppQuery({ queryKey: qk.admin.numbers, queryFn: async () => unwrap(await api.GET("/v1/admin/phone-numbers")) });
}
