"use client";

import { PhoneCall, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type CallStatus } from "@/lib/api/client";
import { Input } from "@/components/ui/input";
import { fullDate } from "@/lib/format";
import { useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useCalls } from "@/lib/queries/calls";
import { useAgents } from "@/lib/queries/agents";

const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound", INBOUND: "Inbound" };

type StatusFilter = "all" | "live" | "answered" | "failed";
const STATUS_FILTERS: { value: StatusFilter; label: string; match: (s: CallStatus) => boolean }[] = [
  { value: "all", label: "All", match: () => true },
  { value: "live", label: "Live", match: (s) => LIVE_STATUSES.has(s) },
  { value: "answered", label: "Finished", match: (s) => s === "COMPLETED" || s === "CALL_ENDED" },
  { value: "failed", label: "Failed", match: (s) => s === "FAILED" },
];

const selectClass =
  "h-9 rounded-lg border bg-background px-2.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring";

export default function CallsPage() {
  const orgId = useOrgId()!;
  const router = useRouter();
  const [status, setStatus] = useState<StatusFilter>("all");
  const [direction, setDirection] = useState("all");
  const [agentId, setAgentId] = useState("all");
  const [q, setQ] = useState("");

  const { data: calls, isPending, isError, refetch } = useCalls(orgId);
  const { data: agents } = useAgents(orgId);
  const agentNames = useMemo(() => new Map(agents?.map((agent) => [agent.id, agent.name])), [agents]);

  const statusMatch = STATUS_FILTERS.find((f) => f.value === status)!.match;
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (calls ?? []).filter(
      (c) =>
        statusMatch(c.status) &&
        (direction === "all" || c.direction === direction) &&
        (agentId === "all" || c.agent_id === agentId) &&
        (!needle || [c.to_number, c.from_number, c.id, agentNames.get(c.agent_id ?? "")].some((v) => v?.toLowerCase().includes(needle))),
    );
  }, [calls, statusMatch, direction, agentId, q, agentNames]);
  const filtered = status !== "all" || direction !== "all" || agentId !== "all" || q !== "";
  const counts = Object.fromEntries(
    STATUS_FILTERS.map((f) => [f.value, (calls ?? []).filter((c) => f.match(c.status)).length]),
  ) as Record<StatusFilter, number>;

  function reset() {
    setStatus("all");
    setDirection("all");
    setAgentId("all");
    setQ("");
  }

  if (calls?.length === 0) {
    return (
      <>
        <PageHeader title="Calls" description="Every call with its status, length and transcript." />
        <EmptyState
          icon={PhoneCall}
          title="No calls yet"
          description="Open an agent and start a test call in your browser, or call a phone number from it."
          action={
            <Button render={<Link href={`/orgs/${orgId}/agents`} />} nativeButton={false}>
              Go to agents
            </Button>
          }
        />
      </>
    );
  }

  return (
    <>
      <PageHeader title="Calls" description="Every call with its status, length and transcript. Newest first." />

      {!calls && isError ? <LoadError title="Call history couldn’t load." retry={() => void refetch()} /> : <>
      <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border bg-card p-3">
        <div role="group" aria-label="Call status" className="inline-flex max-w-full overflow-x-auto rounded-lg border bg-muted/50 p-0.5">
          {STATUS_FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              aria-pressed={status === f.value}
              onClick={() => setStatus(f.value)}
              className={cn(
                "inline-flex min-h-9 shrink-0 items-center gap-1 rounded-md px-2 text-sm text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring sm:gap-1.5 sm:px-3",
                status === f.value && "bg-card font-semibold text-primary shadow-xs",
              )}
            >
              {f.value === "live" && counts.live > 0 && (
                <span className="size-1.5 rounded-full bg-live motion-safe:animate-pulse" />
              )}
              {f.label}
              <span className="text-xs tabular-nums text-muted-foreground">{counts[f.value]}</span>
            </button>
          ))}
        </div>
        <select aria-label="Type" className={`${selectClass} min-w-0 flex-1 lg:flex-none`} value={direction} onChange={(e) => setDirection(e.target.value)}>
          <option value="all">All types</option>
          {Object.entries(DIRECTION).map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
        <select aria-label="Agent" className={`${selectClass} min-w-0 flex-1 lg:max-w-48 lg:flex-none`} value={agentId} onChange={(e) => setAgentId(e.target.value)}>
          <option value="all">All agents</option>
          {agents?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
        <label className="relative ml-auto w-full lg:w-52 lg:flex-1">
          <span className="sr-only">Search by agent, number or call ID</span>
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search agent or number"
            className="h-9 bg-background pl-8"
          />
        </label>
      </div>

      <Card className="overflow-hidden p-0">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-4">Agent</TableHead>
              <TableHead className="hidden sm:table-cell">Type</TableHead>
              <TableHead className="hidden lg:table-cell">When</TableHead>
              <TableHead className="hidden text-right sm:table-cell">Length</TableHead>
              <TableHead className="pr-4 text-right">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isPending &&
              Array.from({ length: 6 }, (_, i) => (
                <TableRow key={i}>
                  <TableCell colSpan={5} className="px-4">
                    <Skeleton className="h-5" />
                  </TableCell>
                </TableRow>
              ))}
            {!isPending && rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="py-10 text-center text-sm text-muted-foreground">
                  No calls match these filters.{" "}
                  {filtered && (
                    <Button variant="link" className="h-auto p-0" onClick={reset}>
                      <X className="size-3.5" /> Clear filters
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            )}
            {rows.map((c) => {
              const href = `/orgs/${orgId}/calls/${c.id}`;
              return (
                <TableRow
                  key={c.id}
                  className="cursor-pointer"
                  onClick={(e) => {
                    if (!(e.target as HTMLElement).closest("a")) router.push(href);
                  }}
                >
                  <TableCell className="py-3 pl-4 whitespace-normal">
                    <Link href={href} className="font-semibold wrap-anywhere hover:text-primary">
                      {agentNames.get(c.agent_id ?? "") ?? "Deleted agent"}
                    </Link>
                    <div className="mt-0.5 text-xs text-muted-foreground sm:hidden">
                      {DIRECTION[c.direction] ?? c.direction}
                      {c.to_number && ` · ${c.to_number}`}
                    </div>
                    <div className="mt-0.5 text-xs text-muted-foreground lg:hidden">
                      <TimeAgo date={c.created_at} />
                      <span className="sm:hidden"> · {formatDuration(c.duration_s)}</span>
                    </div>
                  </TableCell>
                  <TableCell className="hidden sm:table-cell">
                    {DIRECTION[c.direction] ?? c.direction}
                    {c.to_number && <div className="font-mono text-xs text-muted-foreground">{c.to_number}</div>}
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground lg:table-cell" title={fullDate(c.created_at)}>
                    <TimeAgo date={c.created_at} />
                  </TableCell>
                  <TableCell className="hidden text-right tabular-nums sm:table-cell">{formatDuration(c.duration_s)}</TableCell>
                  <TableCell className="pr-4 text-right">
                    <CallStatusBadge status={c.status} />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Card>
      {calls && calls.length >= 500 && (
        <p className="mt-3 text-xs text-muted-foreground">Showing the newest 500 calls.</p>
      )}
      </>}
    </>
  );
}
