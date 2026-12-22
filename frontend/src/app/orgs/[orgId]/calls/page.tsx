"use client";

import { PhoneCall, Search, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { ReviewPanel, type ReviewQueue } from "@/components/calls/review-panel";
import { END_REASONS } from "@/components/calls/call-review";
import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type CallStatus } from "@/lib/api/client";
import { Input } from "@/components/ui/input";
import { fullDate, humanize, parseDate } from "@/lib/format";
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
  "h-10 rounded-lg border border-input bg-card px-2.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring";

export default function CallsPage() {
  const orgId = useOrgId()!;
  const [queue, setQueue] = useState<ReviewQueue | null>(null);
  const params = useSearchParams();
  const status = STATUS_FILTERS.find(f => f.value === params.get("status"))?.value ?? "all";
  const agentId = params.get("agent") || "all";
  function updateFilter(key: string, value: string) {
    const url = new URL(window.location.href);
    if (key === "day") url.searchParams.delete("since");
    if (value === "all" || !value) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
    window.history.replaceState(null, "", url);
  }
  const direction = params.get("type") || "all";
  const day = params.get("day") ?? "";
  const rawSince = params.get("since");
  const since = day && rawSince && Number.isFinite(parseDate(rawSince).getTime()) ? rawSince : "";
  const [q, setQ] = useState("");

  const { data: calls, isPending, isError, refetch } = useCalls(orgId, agentId === "all" ? undefined : agentId);
  const { data: agents } = useAgents(orgId);
  const agentNames = useMemo(() => new Map(agents?.map((agent) => [agent.id, agent.name])), [agents]);

  const statusMatch = STATUS_FILTERS.find((f) => f.value === status)!.match;
  const matching = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (calls ?? []).filter(
      (c) =>
        (direction === "all" || (direction === "phone" ? c.direction !== "WEB" : c.direction === direction)) &&
        (!day || parseDate(c.created_at).toISOString().slice(0,10) === day) &&
        (!since || parseDate(c.created_at) >= parseDate(since)) &&
        (agentId === "all" || c.agent_id === agentId) &&
        (!needle || [c.to_number, c.from_number, c.id, agentNames.get(c.agent_id ?? "")].some((v) => v?.toLowerCase().includes(needle))),
    );
  }, [calls, day, since, direction, agentId, q, agentNames]);
  const rows = matching.filter(c => statusMatch(c.status));
  const filtered = status !== "all" || direction !== "all" || agentId !== "all" || q !== "" || !!day || !!since;
  const counts = Object.fromEntries(
    STATUS_FILTERS.map((f) => [f.value, matching.filter((c) => f.match(c.status)).length]),
  ) as Record<StatusFilter, number>;

  function reset() {
    window.history.replaceState(null, "", window.location.pathname);
    setQ("");
  }

  if (calls?.length === 0 && !filtered) {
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
      <PageHeader title="Calls" description="Select a call to review its recording, transcript and analysis." />

      {!calls && isError && <LoadError title="Call history couldn’t load." retry={() => void refetch()} />}
      <div className="surface mb-4 flex flex-wrap items-center gap-3 p-3">
        <div role="group" aria-label="Call status" className="inline-flex w-full max-w-full flex-wrap gap-1 border-b pb-2">
          {STATUS_FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              aria-pressed={status === f.value}
              onClick={() => updateFilter("status", f.value)}
              className={cn(
                "inline-flex min-h-9 shrink-0 items-center gap-1 rounded-md px-2 text-sm text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring sm:gap-1.5 sm:px-3",
                status === f.value && "bg-accent font-semibold text-accent-foreground",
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
        <select aria-label="Type" className={`${selectClass} min-w-0 flex-1 basis-[42%] lg:w-36 lg:flex-none`} value={direction} onChange={(e) => updateFilter("type", e.target.value)}>
          <option value="all">All types</option>
          <option value="phone">Phone calls</option>
          {Object.entries(DIRECTION).map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
        <select aria-label="Agent" className={`${selectClass} min-w-0 flex-1 basis-[42%] lg:w-40 lg:flex-none`} value={agentId} onChange={(e) => updateFilter("agent", e.target.value)}>
          <option value="all">All agents</option>
          {agentId !== "all" && !agentNames.has(agentId) && <option value={agentId}>Selected agent</option>}
          {agents?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
        <label className="flex h-10 min-w-0 items-center gap-2 rounded-lg border border-input bg-card px-2 text-sm max-lg:w-full">
          <input type="date" value={day} aria-label="Call date in UTC" className="min-w-0 flex-1" onChange={e => updateFilter("day", e.target.value)} />
          <span className="text-xs text-muted-foreground">UTC</span>
        </label>
        <label className="relative ml-auto w-full lg:min-w-48 lg:flex-1">
          <span className="sr-only">Search by agent, number or call ID</span>
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Agent, number or call ID"
            className="pl-8"
          />
        </label>
      </div>

      {filtered && <div className="mb-3 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
        <span role="status">{rows.length} of {calls?.length ?? 0} calls</span>
        {since && <span>From {parseDate(since).toISOString().slice(11,16)} UTC</span>}
        <Button variant="link" size="sm" onClick={reset}><X /> Clear filters</Button>
      </div>}
      {(!isError || calls) && <Card className="overflow-hidden p-0">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-4">Agent</TableHead>
              <TableHead className="hidden sm:table-cell">Type</TableHead>
              <TableHead className="hidden lg:table-cell">When</TableHead>
              <TableHead className="hidden xl:table-cell">End reason</TableHead>
              <TableHead className="hidden text-right sm:table-cell">Length</TableHead>
              <TableHead className="pr-4 text-right">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isPending &&
              Array.from({ length: 6 }, (_, i) => (
                <TableRow key={i}>
                  <TableCell colSpan={6} className="px-4">
                    <Skeleton className="h-5" />
                  </TableCell>
                </TableRow>
              ))}
            {!isPending && rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={6} className="py-10 text-center text-sm text-muted-foreground">
                  No calls match these filters.
                </TableCell>
              </TableRow>
            )}
            {rows.map((c,index) => {
              const number = c.direction === "INBOUND" ? c.from_number : c.to_number;
              const open = () => setQueue({ ids: rows.map(row => row.id), index });
              return (
                <TableRow
                  key={c.id}
                  className="cursor-pointer"
                  onClick={(e) => {
                    if (!(e.target as HTMLElement).closest("button")) open();
                  }}
                >
                  <TableCell className="py-3 pl-4 whitespace-normal">
                    <button type="button" onClick={open} className="text-left font-semibold wrap-anywhere hover:text-primary">
                      {agentNames.get(c.agent_id ?? "") ?? "Deleted agent"}
                    </button>
                    <div className="mt-0.5 text-xs text-muted-foreground sm:hidden">
                      {DIRECTION[c.direction] ?? c.direction}
                      {number && ` · ${number}`}
                    </div>
                    <div className="mt-0.5 text-xs text-muted-foreground lg:hidden">
                      <TimeAgo date={c.created_at} />
                      <span className="sm:hidden"> · {formatDuration(c.duration_s)}</span>
                    </div>
                  </TableCell>
                  <TableCell className="hidden sm:table-cell">
                    {DIRECTION[c.direction] ?? c.direction}
                    {number && <div className="font-mono text-xs text-muted-foreground">{number}</div>}
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground lg:table-cell" title={fullDate(c.created_at)}>
                    <TimeAgo date={c.created_at} />
                  </TableCell>
                  <TableCell className="hidden max-w-56 whitespace-normal text-muted-foreground xl:table-cell">
                    {END_REASONS[c.end_reason] ?? humanize(c.end_reason || "—")}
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
      </Card>}
      <ReviewPanel orgId={orgId} queue={queue} setQueue={setQueue} />
      {calls && calls.length >= 500 && (
        <p className="mt-3 text-xs text-muted-foreground">Only the latest 500 calls in this scope are available. Earlier matches may be missing.</p>
      )}
    </>
  );
}
