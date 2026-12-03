"use client";

import { PhoneCall } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Pager } from "@/components/admin/admin-ui";
import { DIRECTION, END_REASON } from "@/components/admin/labels";
import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Card } from "@/components/ui/card";
import { selectClass } from "@/components/ui/fields";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type CallStatus } from "@/lib/api/client";
import { fullDate, humanize, ms } from "@/lib/format";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useAdminCalls, useAdminOrgs } from "@/lib/queries/admin";

const LIMIT = 50;
const STATUSES: { value: CallStatus | ""; label: string }[] = [
  { value: "", label: "Any status" },
  { value: "COMPLETED", label: "Completed" },
  { value: "CALL_ENDED", label: "Ended by caller" },
  { value: "FAILED", label: "Failed" },
  { value: "IN_PROGRESS", label: "In progress" },
  { value: "QUEUED", label: "Queued" },
];

/** Every call on the platform, newest first, with filters. */
export default function CallLogPage() {
  const [orgId, setOrgId] = useState("");
  const [status, setStatus] = useState<CallStatus | "">("");
  const [direction, setDirection] = useState<"" | "OUTBOUND" | "INBOUND" | "WEB">("");
  const [days, setDays] = useState(7);
  const [offset, setOffset] = useState(0);

  const { data: orgs } = useAdminOrgs();
  const { data, isLoading } = useAdminCalls({ days, limit: LIMIT, offset, org_id: orgId, status: status || undefined, direction: direction || undefined });
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setOffset(0);
  };

  return (
    <>
      <PageHeader title="Call log" description="Calls across all organizations. Open one to read its transcript in that organization's console." />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          label="Call type"
          role="radiogroup"
          value={direction}
          onChange={reset(setDirection)}
          options={[
            { value: "", label: "All" },
            { value: "OUTBOUND", label: "Outbound" },
            { value: "INBOUND", label: "Inbound" },
            { value: "WEB", label: "Browser tests" },
          ]}
        />
        <select aria-label="Organization" className={cn(selectClass, "w-auto min-w-48")} value={orgId} onChange={(e) => reset(setOrgId)(e.target.value)}>
          <option value="">All organizations</option>
          {orgs?.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
        <select aria-label="Status" className={cn(selectClass, "w-auto")} value={status} onChange={(e) => reset(setStatus)(e.target.value as CallStatus | "")}>
          {STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
        <select aria-label="Period" className={cn(selectClass, "w-auto")} value={days} onChange={(e) => reset(setDays)(Number(e.target.value))}>
          <option value={1}>Last 24 hours</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      <Card className="overflow-hidden p-0">
        {isLoading || !data ? (
          <Skeleton className="m-4 h-48" />
        ) : data.items.length === 0 ? (
          <div className="p-6">
            <EmptyState icon={PhoneCall} title="No calls match" description="Try a longer period or clear a filter." />
          </div>
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead className="pl-4">When</TableHead>
                  <TableHead>Organization · agent</TableHead>
                  <TableHead>Type · number</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Length</TableHead>
                  <TableHead className="pr-4 text-right">Avg reply</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="pl-4 whitespace-nowrap text-muted-foreground" title={fullDate(c.created_at)}>
                      <Link href={`/orgs/${c.org_id}/calls/${c.id}`} className="hover:text-primary">
                        <TimeAgo date={c.created_at} />
                      </Link>
                    </TableCell>
                    <TableCell>
                      <Link href={`/admin/orgs/${c.org_id}`} className="font-medium hover:text-primary">
                        {c.org_name}
                      </Link>
                      <div className="text-xs text-muted-foreground">{c.agent_name ?? "Deleted agent"}</div>
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {DIRECTION[c.direction]}
                      <div className="font-mono text-xs">{(c.direction === "INBOUND" ? c.from_number : c.to_number) ?? ""}</div>
                    </TableCell>
                    <TableCell>
                      <CallStatusBadge status={c.status} />
                      {c.status === "FAILED" && c.end_reason && (
                        <div className="mt-1 text-xs text-muted-foreground">{END_REASON[c.end_reason] ?? humanize(c.end_reason)}</div>
                      )}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatDuration(c.duration_s)}</TableCell>
                    <TableCell className={cn("pr-4 text-right tabular-nums", (c.avg_reply_ms ?? 0) > 2000 && "text-destructive")}>
                      {ms(c.avg_reply_ms)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Pager offset={offset} limit={LIMIT} total={data.total} onChange={setOffset} />
          </>
        )}
      </Card>
    </>
  );
}
