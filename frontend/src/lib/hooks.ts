"use client";

import { useParams, usePathname } from "next/navigation";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";
import { useAppQuery } from "@/lib/queries/use-app-query";

export function useMe() {
  return useAppQuery({
    queryKey: qk.me,
    queryFn: async () => {
      const result = await api.GET("/v1/auth/me");
      // Signed out elsewhere (an admin ended the session, or the account was disabled): back to the sign-in page.
      if (result.response.status === 401) await logout();
      return unwrap(result);
    },
  });
}

/** The org id from the URL (/orgs/[orgId]/...), or undefined outside an org.
 * The platform console (/admin/orgs/[orgId]) uses the same param name but is not "inside" that org. */
export function useOrgId(): string | undefined {
  const params = useParams<{ orgId?: string }>();
  const pathname = usePathname();
  if (pathname?.startsWith("/admin")) return undefined;
  return params?.orgId;
}

/** The signed-in user's role in the current org. Platform admins act as OWNER everywhere. */
export function useMyRole(orgId: string | undefined) {
  const { data: me } = useMe();
  if (!me || !orgId) return undefined;
  if (me.is_platform_admin) return "OWNER" as const;
  return me.memberships.find((m) => m.org.id === orgId)?.role;
}

export async function logout() {
  await fetch("/api/auth/logout", { method: "POST" });
  // Full reload on purpose: drops every cached query from the old session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.href = "/login";
}

/** Roles that may create, edit and test agents (matches the API). */
export function canBuildAgents(role: string | undefined): boolean {
  return role === "OWNER" || role === "ADMIN" || role === "BUILDER";
}
