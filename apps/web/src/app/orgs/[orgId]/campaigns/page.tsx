"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { canManageCampaigns } from "@/lib/hooks-campaigns";

const fieldClass = "w-full rounded-md border bg-background px-3 py-2 text-sm";

export default function CampaignsPage() {
  const orgId = useOrgId()!;
  const canManage = canManageCampaigns(useMyRole(orgId));
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);
  const path = { org_id: orgId };

  const { data: campaigns, isLoading } = useQuery({
    queryKey: ["campaigns", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/campaigns", { params: { path } })),
    refetchInterval: 5000,
  });
  const { data: agents } = useQuery({
    queryKey: ["agents", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/agents", { params: { path } })),
  });
  const { data: dnd } = useQuery({
    queryKey: ["dnd", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/dnd", { params: { path } })),
  });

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
      qc.invalidateQueries({ queryKey: ["campaigns", orgId] });
      setCreating(false);
      toast.success("Campaign created. Open it to add contacts.");
    },
    onError: (e) => toast.error(e.message),
  });

  const addDnd = useMutation({
    mutationFn: async (phones: string[]) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/dnd", { params: { path }, body: { phones, reason: "added in console" } })),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["dnd", orgId] });
      toast.success(`${r.added} number(s) added to the do-not-call list`);
    },
    onError: (e) => toast.error(e.message),
  });

  const removeDnd = useMutation({
    mutationFn: async (entry_id: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/dnd/{entry_id}", { params: { path: { ...path, entry_id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dnd", orgId] }),
    onError: (e) => toast.error(e.message),
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    create.mutate(new FormData(e.currentTarget));
  }

  return (
    <>
      <PageHeader
        title="Campaigns"
        description="Call a list of contacts with one agent, inside calling hours, with retries and a do-not-call list."
        action={
          canManage && (
            <Button onClick={() => setCreating((v) => !v)}>
              <Plus className="mr-1 size-4" /> New campaign
            </Button>
          )
        }
      />
      <div className="space-y-6">
        {creating && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">New campaign</CardTitle>
              <CardDescription>Calls only go out between the start and end time (India time). TRAI allows 09:00 to 21:00.</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="name">Name</Label>
                  <Input id="name" name="name" required maxLength={120} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="agent_id">Agent</Label>
                  <select id="agent_id" name="agent_id" required className={`${fieldClass} h-9 py-0`}>
                    {agents?.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="window_start">Calls start at</Label>
                  <Input id="window_start" name="window_start" type="time" defaultValue="09:00" required />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="window_end">Calls stop at</Label>
                  <Input id="window_end" name="window_end" type="time" defaultValue="21:00" required />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="max_concurrency">Calls at once</Label>
                  <Input id="max_concurrency" name="max_concurrency" type="number" min={1} max={50} defaultValue={2} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="max_attempts">Attempts per contact</Label>
                  <Input id="max_attempts" name="max_attempts" type="number" min={1} max={10} defaultValue={3} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="retry_delay_min">Retry after (minutes)</Label>
                  <Input id="retry_delay_min" name="retry_delay_min" type="number" min={1} defaultValue={30} />
                </div>
                <div className="flex items-end">
                  <Button type="submit" disabled={create.isPending}>
                    {create.isPending ? "Creating…" : "Create campaign"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        )}

        <Card>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Progress</TableHead>
                <TableHead>Window</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading && (
                <TableRow>
                  <TableCell colSpan={4}>Loading…</TableCell>
                </TableRow>
              )}
              {campaigns?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-muted-foreground">
                    No campaigns yet.
                  </TableCell>
                </TableRow>
              )}
              {campaigns?.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>
                    <Link href={`/orgs/${orgId}/campaigns/${c.id}`} className="font-medium hover:underline">
                      {c.name}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <Badge variant={c.status === "RUNNING" ? "default" : "secondary"}>{c.status.toLowerCase()}</Badge>
                  </TableCell>
                  <TableCell>
                    {c.progress.done + c.progress.exhausted + c.progress.dnd + c.progress.skipped} / {c.progress.total}
                  </TableCell>
                  <TableCell>
                    {c.window_start}–{c.window_end}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Do-not-call list</CardTitle>
            <CardDescription>
              Numbers here are never dialled by any campaign, including ones already waiting in a list. Remove a number
              only if the person has agreed to be called again.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {canManage && (
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  const input = e.currentTarget.elements.namedItem("phones") as HTMLInputElement;
                  const phones = input.value.split(/[\s,;]+/).filter(Boolean);
                  if (phones.length) addDnd.mutate(phones);
                  input.value = "";
                }}
              >
                <Input name="phones" placeholder="9876543210, 9876543211" />
                <Button type="submit" variant="outline" disabled={addDnd.isPending}>
                  Add
                </Button>
              </form>
            )}
            <div className="flex flex-wrap gap-2">
              {dnd?.length === 0 && <p className="text-sm text-muted-foreground">The list is empty.</p>}
              {dnd?.map((d) => (
                <Badge key={d.id} variant="secondary" className="gap-2">
                  {d.phone}
                  {canManage && (
                    <button type="button" aria-label={`Remove ${d.phone}`} onClick={() => removeDnd.mutate(d.id)}>
                      ×
                    </button>
                  )}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
