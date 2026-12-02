"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Phone, PhoneIncoming } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { CallStatusBadge } from "@/components/calls/call-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { selectClass } from "@/components/ui/fields";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap, type Call } from "@/lib/api/client";
import { timeAgo } from "@/lib/format";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export default function NumbersPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canEdit = canBuildAgents(role);
  const qc = useQueryClient();
  const path = { org_id: orgId };

  const { data: numbers, isLoading } = useQuery({
    queryKey: ["numbers", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/phone-numbers", { params: { path } })),
  });
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path } })),
  });
  const { data: calls } = useQuery({
    queryKey: ["calls", orgId, "list"],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path, query: { limit: 500 } } })),
  });

  // Newest first, so the first inbound call seen for a number is its latest.
  const lastInbound = new Map<string, Call>();
  const inboundCount = new Map<string, number>();
  for (const c of calls ?? []) {
    if (c.direction !== "INBOUND" || !c.to_number) continue;
    if (!lastInbound.has(c.to_number)) lastInbound.set(c.to_number, c);
    inboundCount.set(c.to_number, (inboundCount.get(c.to_number) ?? 0) + 1);
  }

  const setAgent = useMutation({
    mutationFn: async ({ id, agentId }: { id: string; agentId: string | null }) =>
      unwrap(
        await api.PATCH("/v1/orgs/{org_id}/phone-numbers/{number_id}", {
          params: { path: { ...path, number_id: id } },
          body: { inbound_agent_id: agentId },
        }),
      ),
    onSuccess: (n) => {
      toast.success(n.inbound_agent_id ? `${n.e164} is now answered by the agent` : `Calls to ${n.e164} are now rejected`);
      qc.invalidateQueries({ queryKey: ["numbers", orgId] });
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <PageHeader
        title="Phone numbers"
        description="Numbers your callers can dial. Pick the agent that answers each one. Ask us for more numbers."
      />
      {isLoading && (
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-44 rounded-xl" />
          <Skeleton className="h-44 rounded-xl" />
        </div>
      )}
      {numbers?.length === 0 && (
        <EmptyState
          icon={Phone}
          title="No numbers yet"
          description="A platform admin assigns phone numbers to your organization. Once one is here, pick the agent that answers it."
        />
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {numbers?.map((n) => {
          const last = lastInbound.get(n.e164);
          const answering = !!n.inbound_agent_id;
          return (
            <div key={n.id} className="rounded-xl border bg-card p-5">
              <div className="flex items-start gap-3">
                <span
                  className={cn(
                    "grid size-10 shrink-0 place-items-center rounded-lg",
                    answering ? "bg-success/12 text-success" : "bg-muted text-muted-foreground",
                  )}
                >
                  <PhoneIncoming className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-mono text-lg font-semibold tracking-tight">{n.e164}</p>
                  <p className="truncate text-sm text-muted-foreground">{n.label || "No label"}</p>
                </div>
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium",
                    answering ? "bg-success/12 text-success" : "bg-muted text-muted-foreground",
                  )}
                >
                  <span className="size-1.5 rounded-full bg-current" />
                  {answering ? "Answering" : "Rejecting calls"}
                </span>
              </div>

              <div className="mt-5 space-y-1.5">
                <label htmlFor={`agent-${n.id}`} className="text-sm font-medium">
                  Answered by
                </label>
                <select
                  id={`agent-${n.id}`}
                  className={selectClass}
                  disabled={!canEdit || setAgent.isPending}
                  value={n.inbound_agent_id ?? ""}
                  onChange={(e) => setAgent.mutate({ id: n.id, agentId: e.target.value || null })}
                >
                  <option value="">Nobody (reject calls)</option>
                  {agents?.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t pt-4 text-sm">
                {last ? (
                  <>
                    <span className="text-muted-foreground">
                      Last call {timeAgo(last.created_at)}
                      {last.from_number && <span className="font-mono"> from {last.from_number}</span>}
                    </span>
                    <Link
                      href={`/orgs/${orgId}/calls/${last.id}`}
                      className="inline-flex items-center gap-2 font-medium text-primary hover:underline"
                    >
                      <CallStatusBadge status={last.status} />
                      <ArrowUpRight className="size-4" />
                    </Link>
                  </>
                ) : (
                  <span className="text-muted-foreground">No incoming calls yet.</span>
                )}
                {(inboundCount.get(n.e164) ?? 0) > 1 && (
                  <span className="w-full text-xs text-muted-foreground">
                    {inboundCount.get(n.e164)} incoming calls in the last 500 calls
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}
