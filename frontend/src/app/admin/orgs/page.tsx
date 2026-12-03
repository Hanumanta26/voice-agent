"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Building2, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { OrgStatusPill } from "@/components/admin/org-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { num, rate, usd } from "@/lib/format";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useAdminOrgs } from "@/lib/queries/admin";
import { qk } from "@/lib/queries/keys";

type View = "all" | "ACTIVE" | "SUSPENDED" | "deleted";

function slugify(name: string) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export default function AdminOrgsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [view, setView] = useState<View>("all");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [slug, setSlug] = useState("");

  const { data: orgs, isLoading } = useAdminOrgs({ q, status: view === "ACTIVE" || view === "SUSPENDED" ? view : undefined, deleted: view === "deleted" });

  const create = useMutation({
    mutationFn: async (body: Schemas["OrgCreate"]) => unwrap(await api.POST("/v1/orgs", { body })),
    onSuccess: (o) => {
      toast.success(`${o.name} created`);
      setCreating(false);
      setSlug("");
      qc.invalidateQueries({ queryKey: qk.admin.all });
      qc.invalidateQueries({ queryKey: qk.me });
      router.push(`/admin/orgs/${o.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const password = String(f.get("owner_password") ?? "");
    create.mutate({
      name: String(f.get("name")),
      slug,
      concurrency_limit: Number(f.get("concurrency_limit") || 2),
      owner_email: String(f.get("owner_email")),
      owner_full_name: String(f.get("owner_full_name") ?? ""),
      ...(password ? { owner_password: password } : {}),
    });
  }

  return (
    <>
      <PageHeader
        title="Organizations"
        description="Every customer on the platform with its size, activity and health. Open one for the full picture."
        action={
          <Button onClick={() => setCreating(true)}>
            <Plus /> New organization
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input aria-label="Search organizations" placeholder="Search name or slug" value={q} onChange={(e) => setQ(e.target.value)} className="pl-8" />
        </div>
        <Segmented
          label="Show"
          value={view}
          onChange={setView}
          options={[
            { value: "all", label: "All" },
            { value: "ACTIVE", label: "Active" },
            { value: "SUSPENDED", label: "Suspended" },
            { value: "deleted", label: "Deleted" },
          ]}
        />
      </div>

      <Card className="overflow-hidden p-0">
        {isLoading || !orgs ? (
          <Skeleton className="m-4 h-48" />
        ) : orgs.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={Building2}
              title={view === "deleted" ? "No deleted organizations" : q ? "No organization matches" : "No organizations yet"}
              description={view === "deleted" ? "Deleted organizations stay here for 30 days, then they are erased." : undefined}
              action={
                !q && view === "all" ? (
                  <Button onClick={() => setCreating(true)}>
                    <Plus /> New organization
                  </Button>
                ) : undefined
              }
            />
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40 hover:bg-muted/40">
                <TableHead className="pl-4">Organization</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Members</TableHead>
                <TableHead className="text-right">Agents</TableHead>
                <TableHead className="text-right">Lines in use</TableHead>
                <TableHead className="text-right">Calls 30 d</TableHead>
                <TableHead className="text-right">Minutes 30 d</TableHead>
                <TableHead className="text-right">Cost 30 d</TableHead>
                <TableHead className="text-right">Failed 7 d</TableHead>
                <TableHead className="pr-4">{view === "deleted" ? "Deleted" : "Last call"}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {orgs.map((o) => (
                <TableRow key={o.id} className="cursor-pointer" onClick={() => router.push(`/admin/orgs/${o.id}`)}>
                  <TableCell className="pl-4">
                    <Link href={`/admin/orgs/${o.id}`} className="font-medium hover:text-primary" onClick={(e) => e.stopPropagation()}>
                      {o.name}
                    </Link>
                    <div className="font-mono text-xs text-muted-foreground">{o.slug}</div>
                  </TableCell>
                  <TableCell>
                    <OrgStatusPill org={o} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{o.members}</TableCell>
                  <TableCell className="text-right tabular-nums">{o.agents}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", o.live_calls >= o.concurrency_limit && o.live_calls > 0 && "font-medium text-warning")}>
                    {o.live_calls} / {o.concurrency_limit}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{num(o.calls_30d)}</TableCell>
                  <TableCell className="text-right tabular-nums">{num(o.minutes_30d, 1)}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(o.cost_30d)}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", (o.failure_rate_7d ?? 0) >= 0.25 && "font-medium text-destructive")}>
                    {rate(o.failure_rate_7d)}
                  </TableCell>
                  <TableCell className="pr-4 whitespace-nowrap text-muted-foreground">
                    {view === "deleted" && o.deleted_at ? <TimeAgo date={o.deleted_at} /> : o.last_call_at ? <TimeAgo date={o.last_call_at} /> : "Never"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <Dialog open={creating} onOpenChange={setCreating}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={onCreate} className="space-y-4">
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">New organization</DialogTitle>
              <DialogDescription>A customer account with its owner. If the owner has no account yet, give an initial password.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="name">Name</Label>
                <Input id="name" name="name" required minLength={2} onChange={(e) => setSlug(slugify(e.target.value))} autoFocus />
              </div>
              <div className="space-y-1">
                <Label htmlFor="slug">Slug</Label>
                <Input id="slug" value={slug} onChange={(e) => setSlug(e.target.value)} required pattern="[a-z0-9]+(-[a-z0-9]+)*" />
              </div>
              <div className="space-y-1">
                <Label htmlFor="concurrency_limit">Concurrent calls</Label>
                <Input id="concurrency_limit" name="concurrency_limit" type="number" min={1} max={500} defaultValue={2} />
              </div>
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="owner_email">Owner email</Label>
                <Input id="owner_email" name="owner_email" type="email" required />
              </div>
              <div className="space-y-1">
                <Label htmlFor="owner_full_name">Owner name</Label>
                <Input id="owner_full_name" name="owner_full_name" />
              </div>
              <div className="space-y-1">
                <Label htmlFor="owner_password">Initial password</Label>
                <Input id="owner_password" name="owner_password" type="password" minLength={8} placeholder="Only for a new account" />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreating(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                Create organization
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
