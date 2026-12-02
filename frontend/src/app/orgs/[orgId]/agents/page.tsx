"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, Plus, Workflow } from "lucide-react";
import Link from "next/link";

import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { LANGUAGES, api, unwrap, type Call } from "@/lib/api/client";
import { humanize, timeAgo } from "@/lib/format";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";

type AgentStats = { calls: number; answered: number; last?: Call };

export default function AgentsPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canBuild = canBuildAgents(role);

  const { data: agents, isLoading } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path: { org_id: orgId } } })),
  });
  const { data: calls } = useQuery({
    queryKey: ["calls", orgId, "list"],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId }, query: { limit: 500 } } })),
  });

  // Calls come newest first, so the first one seen per agent is its last call.
  const stats = new Map<string, AgentStats>();
  for (const c of calls ?? []) {
    if (!c.agent_id) continue;
    const s = stats.get(c.agent_id) ?? { calls: 0, answered: 0 };
    s.calls += 1;
    if (c.started_at) s.answered += 1;
    s.last ??= c;
    stats.set(c.agent_id, s);
  }

  const newButton = canBuild && (
    <Button size="lg" render={<Link href={`/orgs/${orgId}/agents/new`} />} nativeButton={false}>
      <Plus /> New agent
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Agents"
        description="Each agent is a prompt, a language and a voice. Test it in the browser before it takes real calls."
        action={agents?.length ? newButton : undefined}
      />
      {isLoading && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      )}
      {agents?.length === 0 && (
        <EmptyState
          icon={Bot}
          title="No agents yet"
          description={
            canBuild
              ? "Start from a template such as lead qualification or appointment booking, then talk to it in your browser."
              : "Someone with the Builder role can create the first agent."
          }
          action={newButton}
        />
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {agents?.map((a) => {
          const v = a.current_version;
          const s = stats.get(a.id);
          const Icon = v?.mode === "FLOW" ? Workflow : Bot;
          return (
            <Link
              key={a.id}
              href={`/orgs/${orgId}/agents/${a.id}`}
              className="group flex flex-col rounded-xl border bg-card p-5 transition-colors outline-none hover:border-primary/40 focus-visible:ring-2 focus-visible:ring-ring"
            >
              <div className="flex items-start gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary">
                  <Icon className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="truncate font-heading text-base font-bold group-hover:text-primary">{a.name}</h2>
                  <p className="truncate text-xs text-muted-foreground">{humanize(a.use_case)}</p>
                </div>
                {v ? (
                  <Badge variant="secondary" className="shrink-0">
                    v{v.version}
                  </Badge>
                ) : (
                  <Badge variant="outline">Draft</Badge>
                )}
              </div>
              <div className="mt-4 flex flex-wrap gap-1.5">
                {v && (
                  <>
                    <Badge variant="outline">{v.mode === "FLOW" ? "Flow" : "Prompt"}</Badge>
                    <Badge variant="outline">{LANGUAGES.find((l) => l.value === v.language)?.label ?? v.language}</Badge>
                    {v.kb_ids.length > 0 && <Badge variant="outline">Knowledge</Badge>}
                    {v.tools.length > 0 && <Badge variant="outline">{v.tools.length} tools</Badge>}
                  </>
                )}
              </div>
              <dl className="mt-auto grid grid-cols-3 gap-3 border-t pt-4 text-sm">
                <div>
                  <dt className="text-xs text-muted-foreground">Calls</dt>
                  <dd className="font-semibold tabular-nums">{s?.calls ?? 0}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Answered</dt>
                  <dd className="font-semibold tabular-nums">{s?.calls ? `${Math.round((s.answered / s.calls) * 100)}%` : "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Last call</dt>
                  <dd className="truncate font-semibold">{s?.last ? timeAgo(s.last.created_at) : "—"}</dd>
                </div>
              </dl>
            </Link>
          );
        })}
      </div>
    </>
  );
}
