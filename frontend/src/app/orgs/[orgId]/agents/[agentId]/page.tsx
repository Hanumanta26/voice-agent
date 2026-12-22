"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Headphones, History, PhoneOutgoing, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { AgentForm, type AgentFormValues } from "@/components/agents/agent-form";
import { useOrg } from '@/lib/queries/org';
import { PhoneCall, placeholdersIn } from "@/components/agents/phone-call";
import { ChangeWithAi } from "@/components/agents/change-with-ai";
import { TestCall } from "@/components/agents/test-call";
import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { LANGUAGES, api, unwrap } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useAgent, useAgentVersions } from "@/lib/queries/agents";
import { useAgentCalls } from "@/lib/queries/calls";
import { qk } from "@/lib/queries/keys";

export default function AgentPage() {
  const orgId = useOrgId()!;
  const { agentId } = useParams<{ agentId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const role = useMyRole(orgId);
  const {data:org} = useOrg(orgId);
  const canBuild = canBuildAgents(role);
  const path = { org_id: orgId, agent_id: agentId };
  const [tryWith, setTryWith] = useState<"browser" | "phone">("browser");

  const { data: agent, error } = useAgent(orgId, agentId);
  const { data: calls } = useAgentCalls(orgId, agentId);
  const { data: versions } = useAgentVersions(orgId, agentId);

  const activate = useMutation({
    mutationFn: async (versionId: string) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/versions/{version_id}/activate", {
          params: { path: { ...path, version_id: versionId } },
        }),
      ),
    onSuccess: (a) => {
      toast.success(`Version ${a.current_version?.version} is live`);
      qc.invalidateQueries({ queryKey: qk.agents.detail(orgId, agentId) });
      qc.invalidateQueries({ queryKey: qk.agents.list(orgId) });
    },
    onError: (e) => toast.error(e.message),
  });

  const save = useMutation({
    mutationFn: async ({ name, config }: AgentFormValues) => {
      if (agent && name !== agent.name) {
        unwrap(await api.PATCH("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path }, body: { name } }));
      }
      return unwrap(await api.PUT("/v1/orgs/{org_id}/agents/{agent_id}/config", { params: { path }, body: config }));
    },
    onSuccess: (v) => {
      toast.success(`Saved as version ${v.version}. It is live now.`);
      qc.invalidateQueries({ queryKey: qk.agents.detail(orgId, agentId) });
      qc.invalidateQueries({ queryKey: qk.agents.versions(orgId, agentId) });
      qc.invalidateQueries({ queryKey: qk.agents.list(orgId) });
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/v1/orgs/{org_id}/agents/{agent_id}", { params: { path } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.agents.list(orgId) });
      toast.success("Agent deleted");
      router.push(`/orgs/${orgId}/agents`);
    },
    onError: (e) => toast.error(e.message),
  });

  const back = (
    <Link
      href={`/orgs/${orgId}/agents`}
      className="mb-3 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4" /> All agents
    </Link>
  );

  if (error) {
    return (
      <>
        {back}
        <Alert variant="destructive">
          <AlertTitle>Could not load this agent</AlertTitle>
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      </>
    );
  }
  if (!agent) {
    return (
      <>
        {back}
        <Skeleton className="mb-8 h-10 w-64" />
        <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(300px,2fr)]">
          <Skeleton className="h-[480px] rounded-xl" />
          <Skeleton className="h-64 rounded-xl" />
        </div>
      </>
    );
  }

  const v = agent.current_version;
  const nextVersion = Math.max(0, ...(versions?.map((x) => x.version) ?? [v?.version ?? 0])) + 1;

  return (
    <>
      {back}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="font-heading text-3xl font-semibold tracking-tight wrap-anywhere">{agent.name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {v ? (
              <>
                <Badge className="bg-success/12 text-success">v{v.version} live</Badge>
                <Badge variant="secondary">{v.mode === "FLOW" ? "Step-by-step flow" : "Free prompt"}</Badge>
                <Badge variant="secondary">{LANGUAGES.find((l) => l.value === v.language)?.label ?? v.language}</Badge>
                {v.kb_ids.length > 0 && <Badge variant="secondary">{v.kb_ids.length} knowledge</Badge>}
                {v.tools.length > 0 && <Badge variant="secondary">{v.tools.length} tools</Badge>}
              </>
            ) : (
              <Badge variant="outline">Not saved yet</Badge>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a href="#versions" className={buttonVariants({ variant: "outline" })}><History /> Versions</a>
          <Link className={buttonVariants({ variant: "outline" })} href={`/orgs/${orgId}/calls?agent=${agentId}`}>Call history</Link>
          {canBuild && <a className={buttonVariants()} href="#test-agent"><Headphones /> Test agent</a>}
        </div>
      </div>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(325px,2fr)]">
        <div className="min-w-0 space-y-5">
          <AgentForm
            key={v?.id}
            initialName={agent.name}
            initial={v}
            submitLabel="Save new version"
            saveHint={canBuild ? `Saving creates version ${nextVersion} and makes it live.` : undefined}
            pending={save.isPending}
            readOnly={!canBuild}
            onSubmit={(values) => save.mutate(values)}
          />
        </div>
        <aside id="test-agent" className="min-w-0 scroll-mt-20 space-y-4 lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6.5rem)] lg:overflow-y-auto lg:p-0.5">
          {canBuild ? (
            <>
              {v && <p className="text-sm text-muted-foreground">Testing <strong className="text-foreground">version {v.version}</strong>. Unsaved changes are excluded.</p>}
              {org?.plan !== "TRIAL" && <Segmented
                label="Try the agent"
                value={tryWith}
                onChange={setTryWith}
                className="w-full [&>button]:flex-1 [&>button]:justify-center"
                options={[
                  { value: "browser", label: <><Headphones className="size-4" /> Browser</> },
                  { value: "phone", label: <><PhoneOutgoing className="size-4" /> Phone</> },
                ]}
              />}
              {/* Keep both sessions mounted while the user switches modes. */}
              <div className={cn(tryWith !== "browser" && "hidden")}>
                <TestCall orgId={orgId} agentId={agent.id} disabled={!v} />
              </div>
              <div className={cn(tryWith !== "phone" && "hidden")}>
                {org?.plan !== "TRIAL" && <PhoneCall orgId={orgId} agentId={agent.id} fields={placeholdersIn(v)} disabled={!v} />}
              </div>
              {v && <ChangeWithAi orgId={orgId} agentId={agent.id} nextVersion={nextVersion} />}
            </>
          ) : (
            <p className="surface p-4 text-sm text-muted-foreground">Your role allows you to view this agent. A builder can edit and test it.</p>
          )}
        </aside>
      </div>
      <div id="versions" className="mt-8 grid scroll-mt-20 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>Versions</CardTitle>
            {canBuild && (
              <Button
                variant="ghost" size="sm" className="text-destructive"
                disabled={remove.isPending}
                onClick={async () =>
                  (await confirm({
                    title: `Delete "${agent.name}"?`,
                    description: "The agent stops taking calls. Its past calls and their transcripts are kept.",
                    action: "Delete agent",
                  })) && remove.mutate()
                }
              >
                <Trash2 /> Delete agent
              </Button>
            )}
          </CardHeader>
          <CardContent>
            <ol className="divide-y text-sm">
              {versions?.map((ver) => {
                const live = ver.id === v?.id;
                return (
                  <li key={ver.id} className="flex min-h-11 items-center justify-between gap-3 py-2">
                    <span className="flex min-w-0 items-center gap-3">
                      <span
                        className={cn(
                          "grid size-8 shrink-0 place-items-center rounded-lg font-heading text-xs font-bold",
                          live ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground",
                        )}
                      >
                        v{ver.version}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate">{ver.mode === "FLOW" ? "Step-by-step flow" : "Free prompt"}</span>
                        <span className="block text-xs text-muted-foreground"><TimeAgo date={ver.created_at} /></span>
                      </span>
                    </span>
                    {live ? (
                      <Badge className="bg-success/12 text-success">Live</Badge>
                    ) : (
                      canBuild && (
                        <Button size="sm" variant="outline" disabled={activate.isPending} onClick={() => activate.mutate(ver.id)}>
                          Make live
                        </Button>
                      )
                    )}
                  </li>
                );
              })}
            </ol>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="font-heading text-base">Recent calls</CardTitle>
            <Link href={`/orgs/${orgId}/calls?agent=${agentId}`} className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
              All calls <ArrowRight className="size-3.5" />
            </Link>
          </CardHeader>
          <CardContent>
            {calls?.length === 0 && <p className="text-sm text-muted-foreground">No calls yet. Start a test call above.</p>}
            <ul className="divide-y text-sm">
              {calls?.map((c) => (
                <li key={c.id}>
                  <Link
                    href={`/orgs/${orgId}/calls/${c.id}`}
                    className="flex min-h-11 items-center justify-between gap-3 py-2 hover:text-primary"
                  >
                    <span className="text-muted-foreground"><TimeAgo date={c.created_at} /></span>
                    <span className="flex items-center gap-3">
                      <span className="tabular-nums">{formatDuration(c.duration_s)}</span>
                      <CallStatusBadge status={c.status} />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
