"use client";

import Link from "next/link";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api/client";
import { TimeAgo } from "@/components/ui/time-ago";
import { fullDate, humanize } from "@/lib/format";

/** Readable words for audit actions; unknown ones fall back to "Org updated" style. */
const ACTIONS: Record<string, string> = {
  "org.created": "Created the organization",
  "org.updated": "Changed organization settings",
  "org.deleted": "Deleted the organization",
  "org.restored": "Restored the organization",
  "org.purged": "Erased the organization for good",
  "member.added": "Added a member",
  "member.removed": "Removed a member",
  "member.role_changed": "Changed a member's role",
  "api_key.created": "Created an API key",
  "api_key.revoked": "Revoked an API key",
  "user.created": "Created a user",
  "user.disable": "Disabled a user",
  "user.enable": "Enabled a user",
  "user.unlock": "Unlocked a user",
  "user.sign_out": "Signed a user out everywhere",
  "user.reset_password": "Reset a user's password",
  "user.password_changed": "Changed their password",
  "user.locked": "Account locked after failed sign-ins",
  "platform_admin.granted": "Granted platform admin",
  "platform_admin.revoked": "Removed platform admin",
  "admin.call_hangup": "Ended a live call",
  "admin.campaign_pause": "Paused a campaign",
  "admin.campaign_resume": "Resumed a campaign",
};

export function actionLabel(action: string): string {
  return ACTIONS[action] ?? humanize(action.replace(/[._]/g, " "));
}

function details(d: Record<string, unknown>): string {
  return Object.entries(d)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${humanize(k)}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

export function AuditTable({ rows, showOrg = true, empty }: { rows: Schemas["AuditRow"][]; showOrg?: boolean; empty: string }) {
  if (rows.length === 0) return <p className="p-6 text-sm text-muted-foreground">{empty}</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow className="bg-muted/40 hover:bg-muted/40">
          <TableHead className="pl-4">When</TableHead>
          <TableHead>Who</TableHead>
          <TableHead>What</TableHead>
          {showOrg && <TableHead>Organization</TableHead>}
          <TableHead className="pr-4">Why</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => {
          const extra = details(r.details);
          return (
            <TableRow key={r.id} className="align-top">
              <TableCell className="pl-4 whitespace-nowrap text-muted-foreground" title={fullDate(r.created_at)}>
                <TimeAgo date={r.created_at} />
              </TableCell>
              <TableCell className="max-w-48">
                <span className="block truncate">{r.actor_email ?? "System"}</span>
                {r.ip && <span className="block font-mono text-xs text-muted-foreground">{r.ip}</span>}
              </TableCell>
              <TableCell className="max-w-80 whitespace-normal">
                <span className="font-medium">{actionLabel(r.action)}</span>
                {r.target && <span className="text-muted-foreground"> · {r.target}</span>}
                {extra && <span className="mt-0.5 block text-xs break-words text-muted-foreground">{extra}</span>}
              </TableCell>
              {showOrg && (
                <TableCell>
                  {r.org_id ? (
                    <Link href={`/admin/orgs/${r.org_id}`} className="hover:text-primary">
                      {r.org_name ?? "Deleted organization"}
                    </Link>
                  ) : (
                    <span className="text-muted-foreground">Platform</span>
                  )}
                </TableCell>
              )}
              <TableCell className="max-w-64 pr-4 whitespace-normal text-muted-foreground">{r.reason || "—"}</TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
