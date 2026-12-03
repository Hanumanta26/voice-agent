"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Pager } from "@/components/admin/admin-ui";
import { actionLabel, AuditTable } from "@/components/admin/audit-table";
import { PageHeader } from "@/components/shell/app-shell";
import { Card } from "@/components/ui/card";
import { selectClass } from "@/components/ui/fields";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { useAdminAudit, useAdminOrgs } from "@/lib/queries/admin";

const LIMIT = 50;
const AREAS = [
  { value: "", label: "Everything" },
  { value: "admin.", label: "Platform admin actions" },
  { value: "org.", label: "Organizations" },
  { value: "user.", label: "User accounts" },
  { value: "platform_admin.", label: "Platform admin access" },
  { value: "member.", label: "Members" },
  { value: "api_key.", label: "API keys" },
  { value: "campaign.", label: "Campaigns" },
];

/** Who changed what, across the whole platform. */
export default function AuditPage() {
  const params = useSearchParams();
  const [orgId, setOrgId] = useState(params.get("org_id") ?? "");
  const [action, setAction] = useState("");
  const [days, setDays] = useState(30);
  const [offset, setOffset] = useState(0);

  const { data: orgs } = useAdminOrgs();
  const { data, isLoading } = useAdminAudit({ days, limit: LIMIT, offset, org_id: orgId, action });
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setOffset(0);
  };
  // Exact actions seen so far, offered after the broad areas.
  const exact = (data?.actions ?? []).filter((a) => !AREAS.some((x) => x.value === a));

  return (
    <>
      <PageHeader
        title="Audit log"
        description="Every change by people and by the platform: who, what, when, from which address, and why (for sensitive admin actions)."
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select aria-label="Area" className={cn(selectClass, "w-auto")} value={action} onChange={(e) => reset(setAction)(e.target.value)}>
          {AREAS.map((a) => (
            <option key={a.value} value={a.value}>
              {a.label}
            </option>
          ))}
          {exact.length > 0 && (
            <optgroup label="One action">
              {exact.map((a) => (
                <option key={a} value={a}>
                  {actionLabel(a)}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        <select aria-label="Organization" className={cn(selectClass, "w-auto min-w-48")} value={orgId} onChange={(e) => reset(setOrgId)(e.target.value)}>
          <option value="">All organizations and platform</option>
          {orgs?.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
        <select aria-label="Period" className={cn(selectClass, "w-auto")} value={days} onChange={(e) => reset(setDays)(Number(e.target.value))}>
          <option value={1}>Last 24 hours</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={365}>Last year</option>
        </select>
      </div>
      <Card className="overflow-hidden p-0">
        {isLoading || !data ? (
          <Skeleton className="m-4 h-48" />
        ) : (
          <>
            <AuditTable rows={data.items} empty="Nothing recorded for these filters." />
            <Pager offset={offset} limit={LIMIT} total={data.total} onChange={setOffset} />
          </>
        )}
      </Card>
    </>
  );
}
