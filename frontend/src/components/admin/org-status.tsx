import { StatusPill } from "@/components/calls/call-status";
import type { Schemas } from "@/lib/api/client";

export function OrgStatusPill({ org }: { org: Pick<Schemas["AdminOrgRow"], "status" | "deleted_at"> }) {
  if (org.deleted_at) return <StatusPill tone="danger">Deleted</StatusPill>;
  return org.status === "ACTIVE" ? <StatusPill tone="success">Active</StatusPill> : <StatusPill tone="warning">Suspended</StatusPill>;
}
