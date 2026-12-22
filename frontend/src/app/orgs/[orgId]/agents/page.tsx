"use client";

import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Bot, Plus, Workflow, History, AudioLines, Search, Sparkles } from "lucide-react";
import Link from "next/link";

import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { LANGUAGES, type Call } from "@/lib/api/client";
import { humanize } from "@/lib/format";
import { TimeAgo } from "@/components/ui/time-ago";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { useAgents } from "@/lib/queries/agents";
import { useCalls } from "@/lib/queries/calls";

type AgentStats = { calls: number; answered: number; last?: Call };

export default function AgentsPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canBuild = canBuildAgents(role);

  const { data: agents, isPending, isError, refetch } = useAgents(orgId);
  const [mode, setMode] = useState("all");
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const matches = agents?.filter(a => (mode === "all" || (a.current_version?.mode ?? "draft") === mode) && [a.name, humanize(a.use_case), a.current_version?.mode ?? "Draft",
    LANGUAGES.find(l => l.value === a.current_version?.language)?.label].some(v => v?.toLowerCase().includes(needle)));
  const { data: calls } = useCalls(orgId);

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
        description="Manage scripts, test voices and review activity from the latest 500 calls."
        action={canBuild && <div className="flex flex-wrap items-center gap-2">
          <Link className={buttonVariants({variant:"outline",size:"lg"})} href={`/orgs/${orgId}/agents/design`}><Sparkles /> Create with AI</Link>
          {!!agents?.length && newButton}
        </div>}
      />
      {!agents && isError && <LoadError title="Agents couldn’t load." retry={() => void refetch()} />}
      {isPending && (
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
      {!!agents?.length && (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <label className="relative w-full max-w-sm">
            <Search className="absolute top-3 left-3 size-4 text-muted-foreground" />
            <Input type="search" className="pl-9" aria-label="Search agents" placeholder="Search name, task or language" value={query} onChange={e => setQuery(e.target.value)} />
          </label>
          <select value={mode} aria-label="Agent mode" onChange={e => setMode(e.target.value)} className="h-10 rounded-lg border border-input bg-card px-3 text-sm">
            <option value="all">All modes</option><option value="PROMPT">Prompt</option><option value="FLOW">Flow</option><option value="draft">Draft</option>
          </select>
          <span role="status" className="ml-auto text-sm text-muted-foreground">{matches?.length} of {agents.length} agents</span>
        </div>
      )}
      {!!agents?.length && !matches?.length && <EmptyState icon={Search} title="No matching agents" action={<Button variant="outline" onClick={() => {setMode("all"); setQuery("");}}>Clear search</Button>} />}
      {!!matches?.length && <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:divide-y xl:gap-0 xl:overflow-hidden xl:rounded-xl xl:border xl:bg-card">
        <div className="col-span-2 hidden grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_minmax(0,1fr)_240px] items-center gap-5 bg-muted/50 px-5 py-3 text-xs font-medium text-muted-foreground xl:grid">
          <span>Agent</span><span>Configuration</span>
          <div className="grid grid-cols-3 gap-1"><span>Calls</span><span>Answered</span><span>Last call</span></div>
          <span className="text-right">Actions</span>
        </div>
        {matches?.map((a) => {
          const v = a.current_version;
          const s = stats.get(a.id);
          const Icon = v?.mode === "FLOW" ? Workflow : Bot;
          return (
            <article key={a.id} className="group relative flex min-w-0 flex-col rounded-xl border bg-card p-5 transition hover:border-primary/35 xl:col-span-2 xl:grid xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_minmax(0,1fr)_240px] xl:items-center xl:gap-5 xl:rounded-none xl:border-x-0 xl:border-t-0 xl:py-4 xl:hover:bg-muted/40"
            >
              <div className="flex min-w-0 items-center gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary">
                  <Icon className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="truncate text-sm font-semibold group-hover:text-primary"><Link className="after:absolute after:inset-0 after:rounded-xl" href={`/orgs/${orgId}/agents/${a.id}`}>{a.name}</Link></h2>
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
              <div className="my-5 flex flex-wrap gap-1.5 xl:my-0">
                {v && (
                  <>
                    <Badge variant="outline">{v.mode === "FLOW" ? "Flow" : "Prompt"}</Badge>
                    <Badge variant="outline">{LANGUAGES.find((l) => l.value === v.language)?.label ?? v.language}</Badge>
                    {v.kb_ids.length > 0 && <Badge variant="outline">Knowledge</Badge>}
                    {v.tools.length > 0 && <Badge variant="outline">{v.tools.length} tools</Badge>}
                  </>
                )}
              </div>
              <dl className="mt-auto grid grid-cols-3 gap-3 border-t pt-4 text-sm xl:mt-0 xl:gap-1 xl:border-0 xl:pt-0 xl:[&_dd]:font-medium xl:[&_dt]:sr-only">
                <div>
                  <dt className="text-xs text-muted-foreground">Calls</dt>
                  <dd className="font-semibold tabular-nums">{calls ? s?.calls ?? 0 : "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Answered</dt>
                  <dd className="font-semibold tabular-nums">{s?.calls ? `${Math.round((s.answered / s.calls) * 100)}%` : "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">Last call</dt>
                  <dd className="truncate font-semibold">{s?.last ? <TimeAgo date={s.last.created_at} /> : "—"}</dd>
                </div>
              </dl>
              <div className="relative mt-5 flex flex-wrap justify-between gap-2 xl:mt-0 xl:flex-nowrap xl:justify-end">
                <Link className={buttonVariants({variant:"ghost", size:"sm"})} href={`/orgs/${orgId}/calls?agent=${a.id}`}><History /> Call history</Link>
                {v && canBuild && <Link className={buttonVariants({variant:"secondary",size:"sm"})} href={`/orgs/${orgId}/playground?agent=${a.id}`}><AudioLines /> Test agent</Link>}
              </div>
            </article>
          );
        })}
      </div>}
    </>
  );
}
