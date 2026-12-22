"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Ban, Clock, Loader2, Megaphone, Plus, X } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { CampaignStatusPill, finishedCount, ProgressBar } from "@/components/campaigns/progress";
import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { canManageCampaigns } from "@/lib/hooks-campaigns";
import { useCampaigns, useDnd } from "@/lib/queries/campaigns";
import { useAgents } from "@/lib/queries/agents";
import { qk } from "@/lib/queries/keys";

export default function CampaignsPage() {
  const orgId = useOrgId()!;
  const canManage = canManageCampaigns(useMyRole(orgId));
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);
  const path = { org_id: orgId };

  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const { data: campaigns, isLoading, isError, refetch } = useCampaigns(orgId);
  const { data: agents } = useAgents(orgId);
  const { data: dnd, isError: dndError, refetch: retryDnd } = useDnd(orgId);
  const agentName = (id: string) => agents?.find((a) => a.id === id)?.name ?? "Deleted agent";

  const create = useMutation({
    mutationFn: async (f: FormData) => {
      const n = (k: string) => Number(f.get(k));
      return unwrap(
        await api.POST("/v1/orgs/{org_id}/campaigns", {
          params: { path },
          body: {
            name: String(f.get("name")),
            agent_id: String(f.get("agent_id")),
            timezone: "Asia/Kolkata",
            window_start: String(f.get("window_start")),
            window_end: String(f.get("window_end")),
            max_concurrency: n("max_concurrency"),
            max_attempts: n("max_attempts"),
            retry_delay_min: n("retry_delay_min"),
          },
        }),
      );
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.campaigns.list(orgId) });
      setCreating(false);
      toast.success("Campaign created. Open it to add contacts.");
    },
    onError: (e) => toast.error(e.message),
  });

  const addDnd = useMutation({
    mutationFn: async (phones: string[]) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/dnd", { params: { path }, body: { phones, reason: "added in console" } })),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: qk.campaigns.dnd(orgId) });
      toast.success(`${r.added} number(s) added to the do-not-call list`);
    },
    onError: (e) => toast.error(e.message),
  });

  const removeDnd = useMutation({
    mutationFn: async (entry_id: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/dnd/{entry_id}", { params: { path: { ...path, entry_id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.campaigns.dnd(orgId) }),
    onError: (e) => toast.error(e.message),
  });

  const needle = query.trim().toLowerCase();
  const visible = campaigns?.filter(c => (status === "all" || c.status === status) &&
    [c.name, agentName(c.agent_id)].some(name => name.toLowerCase().includes(needle)));
  const newButton = canManage && (agents?.length === 0 ?
    <Button render={<Link href={`/orgs/${orgId}/agents`} />} nativeButton={false}>Go to agents</Button> :
    <Button size="lg" onClick={() => setCreating(true)} disabled={!agents}>
      <Plus /> New campaign
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Campaigns"
        description="Call a list of contacts with one agent, inside calling hours, with retries and a do-not-call list."
        action={campaigns?.length ? newButton : undefined}
      />

      <Dialog open={creating} onOpenChange={setCreating}>
        <DialogContent className="sm:max-w-lg">
          <form
            className="grid gap-5"
            onSubmit={(e: FormEvent<HTMLFormElement>) => {
              e.preventDefault();
              create.mutate(new FormData(e.currentTarget));
            }}
          >
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">New campaign</DialogTitle>
              <DialogDescription>
                Calls only go out between the start and end time, India time. TRAI allows 09:00 to 21:00.
              </DialogDescription>
            </DialogHeader>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="name">Name</Label>
                <Input id="name" name="name" required maxLength={120} placeholder="March home-loan leads" autoFocus />
              </div>
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="agent_id">Agent</Label>
                <select id="agent_id" name="agent_id" required className={selectClass}>
                  {agents?.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="window_start">Calls start at</Label>
                <Input id="window_start" name="window_start" type="time" defaultValue="09:00" required />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="window_end">Calls stop at</Label>
                <Input id="window_end" name="window_end" type="time" defaultValue="21:00" required />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="max_concurrency">Calls at once</Label>
                <Input id="max_concurrency" name="max_concurrency" type="number" min={1} max={50} defaultValue={2} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="max_attempts">Attempts per contact</Label>
                <Input id="max_attempts" name="max_attempts" type="number" min={1} max={10} defaultValue={3} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="retry_delay_min">Retry after (minutes)</Label>
                <Input id="retry_delay_min" name="retry_delay_min" type="number" min={1} defaultValue={30} />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreating(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending && <Loader2 className="animate-spin" />} Create campaign
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <div className="space-y-8">
        {!campaigns && isError && <LoadError title="Campaigns couldn’t load." retry={() => void refetch()} />}
        {isLoading && (
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-40 rounded-xl" />
            <Skeleton className="h-40 rounded-xl" />
          </div>
        )}
        {campaigns?.length === 0 && (
          <EmptyState
            icon={Megaphone}
            title="No campaigns yet"
            description={
              agents?.length === 0
                ? "Create an agent first. A campaign calls a list of contacts with one agent."
                : "Pick an agent, upload a CSV of contacts and start. Calls stay inside your calling hours and retry the ones that did not answer."
            }
            action={newButton}
          />
        )}
        {campaigns && campaigns.length > 0 && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <Input type="search" className="sm:max-w-sm" aria-label="Search campaigns" placeholder="Search campaign or agent" value={query} onChange={e => setQuery(e.target.value)} />
              <select className={selectClass + " sm:max-w-44"} value={status} aria-label="Campaign status" onChange={e => setStatus(e.target.value)}>
                <option value="all">All statuses</option>
                {["Running", "Paused", "Draft", "Completed", "Cancelled"].map(label => <option key={label} value={label.toUpperCase()}>{label}</option>)}
              </select>
              <span role="status" className="text-sm text-muted-foreground sm:ml-auto">{visible?.length} of {campaigns.length} campaigns</span>
            </div>
            {!visible?.length && <EmptyState title="No matching campaigns" action={<Button variant="outline" onClick={() => {setStatus("all"); setQuery("");}}>Clear filters</Button>} />}
            <div className="grid gap-4 lg:grid-cols-2">
              {visible?.map((c) => {
                const done = finishedCount(c.progress);
                return (
                  <Link
                    key={c.id}
                    href={`/orgs/${orgId}/campaigns/${c.id}`}
                    className="surface group p-5 transition-colors outline-none hover:border-primary/40 focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h2 className="truncate font-heading text-base font-bold group-hover:text-primary">{c.name}</h2>
                        <p className="truncate text-xs text-muted-foreground">
                          {agentName(c.agent_id)} · created <TimeAgo date={c.created_at} />
                        </p>
                      </div>
                      <CampaignStatusPill status={c.status} />
                    </div>
                    <div className="mt-5 mb-2 flex items-baseline justify-between text-sm">
                      <span>
                        <span className="font-heading text-2xl font-extrabold tabular-nums">{done}</span>
                        <span className="text-muted-foreground"> of {c.progress.total} contacts</span>
                      </span>
                      <span className="font-semibold tabular-nums">
                        {c.progress.total ? Math.round((done / c.progress.total) * 100) : 0}%
                      </span>
                    </div>
                    <ProgressBar progress={c.progress} size="sm" />
                    <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="size-3.5" /> {c.window_start.slice(0, 5)}–{c.window_end.slice(0, 5)}
                      </span>
                      <span>{c.max_concurrency} at once</span>
                      <span>{c.max_attempts} attempts</span>
                      {c.progress.calling > 0 && <span className="font-medium text-live">{c.progress.calling} on a call</span>}
                    </div>
                  </Link>
                );
              })}
            </div>
          </section>
        )}

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 font-heading text-base">
              <Ban className="size-4 text-warning" /> Do-not-call list
              {dnd && dnd.length > 0 && <span className="text-sm font-normal text-muted-foreground">{dnd.length}</span>}
            </CardTitle>
            <CardDescription>
              Numbers here are never dialled by any campaign, including ones already waiting in a list. Remove a number only
              if the person has agreed to be called again.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {canManage && (
              <form
                className="flex max-w-xl gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  const input = e.currentTarget.elements.namedItem("phones") as HTMLInputElement;
                  const phones = input.value.split(/[\s,;]+/).filter(Boolean);
                  if (phones.length) addDnd.mutate(phones);
                  input.value = "";
                }}
              >
                <Input name="phones" aria-label="Phone numbers" placeholder="9876543210, 9876543211" className="h-9 font-mono" />
                <Button type="submit" variant="outline" disabled={addDnd.isPending}>
                  Add
                </Button>
              </form>
            )}
            {!dnd && dndError && <LoadError title="The do-not-call list couldn’t load." retry={() => void retryDnd()} />}
            {dnd?.length === 0 && <p className="text-sm text-muted-foreground">The list is empty.</p>}
            <ul className="flex flex-wrap gap-2">
              {dnd?.map((d) => (
                <li
                  key={d.id}
                  className="inline-flex items-center gap-1 rounded-full border bg-muted/40 py-1 pr-1 pl-3 font-mono text-xs"
                >
                  {d.phone}
                  {canManage && (
                    <button
                      type="button"
                      aria-label={`Remove ${d.phone}`}
                      onClick={() => removeDnd.mutate(d.id)}
                      className="grid size-6 place-items-center rounded-full text-muted-foreground outline-none hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <X className="size-3.5" />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
