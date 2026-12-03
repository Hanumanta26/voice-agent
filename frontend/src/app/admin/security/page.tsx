"use client";

import { CircleCheck, Search, XCircle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Pager } from "@/components/admin/admin-ui";
import { StatTile } from "@/components/charts/stats";
import { PageHeader } from "@/components/shell/app-shell";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TimeAgo } from "@/components/ui/time-ago";
import { fullDate } from "@/lib/format";
import { useAdminAuthEvents } from "@/lib/queries/admin";

const LIMIT = 50;
const FAILURE: Record<string, string> = {
  wrong_password: "Wrong password",
  unknown_email: "No such account",
  locked: "Account locked",
  disabled: "Account disabled",
};

/** Sign-in attempts across the platform: spot guessing, locked accounts and odd addresses. */
export default function SignInsPage() {
  const [email, setEmail] = useState("");
  const [ok, setOk] = useState<"" | "true" | "false">("");
  const [offset, setOffset] = useState(0);
  const { data, isLoading } = useAdminAuthEvents({ days: 30, limit: LIMIT, offset, email, ok: ok ? ok === "true" : undefined });

  return (
    <>
      <PageHeader
        title="Sign-ins"
        description="Every sign-in attempt for the last 30 days. Accounts lock for 15 minutes after 20 wrong passwords in a row."
      />
      {data && (
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <StatTile label="Failed sign-ins (24 h)" value={data.failed_24h} hint="Wrong passwords, unknown emails, locked accounts" />
          <StatTile
            label="Locked accounts now"
            value={data.locked_now}
            hint={
              data.locked_now ? (
                <Link href="/admin/users" className="text-primary hover:underline">
                  Review in Users
                </Link>
              ) : (
                "None"
              )
            }
          />
          <StatTile label="Attempts shown" value={data.total} hint="matching the filters, 30 days" />
        </div>
      )}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Search by email"
            placeholder="Search email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              setOffset(0);
            }}
            className="pl-8"
          />
        </div>
        <Segmented
          label="Result"
          role="radiogroup"
          value={ok}
          onChange={(v) => {
            setOk(v);
            setOffset(0);
          }}
          options={[
            { value: "", label: "All" },
            { value: "false", label: "Failed" },
            { value: "true", label: "Succeeded" },
          ]}
        />
      </div>
      <Card className="overflow-hidden p-0">
        {isLoading || !data ? (
          <Skeleton className="m-4 h-48" />
        ) : data.items.length === 0 ? (
          <p className="p-6 text-sm text-muted-foreground">No sign-in attempts match.</p>
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead className="pl-4">When</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead>Address</TableHead>
                  <TableHead className="pr-4">Browser</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((e) => (
                  <TableRow key={e.id}>
                    <TableCell className="pl-4 whitespace-nowrap text-muted-foreground" title={fullDate(e.created_at)}>
                      <TimeAgo date={e.created_at} />
                    </TableCell>
                    <TableCell>
                      {e.user_id ? (
                        <Link href={`/admin/users?user=${e.user_id}`} className="hover:text-primary">
                          {e.email}
                        </Link>
                      ) : (
                        e.email
                      )}
                    </TableCell>
                    <TableCell>
                      {e.ok ? (
                        <span className="inline-flex items-center gap-1.5 text-success">
                          <CircleCheck className="size-4" /> Signed in
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-destructive">
                          <XCircle className="size-4" /> {FAILURE[e.failure] ?? e.failure}
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs">{e.ip ?? "—"}</TableCell>
                    <TableCell className="max-w-64 truncate pr-4 text-xs text-muted-foreground" title={e.user_agent}>
                      {e.user_agent || "—"}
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
