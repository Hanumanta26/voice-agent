"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Pencil, RotateCcw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Field, useReasonPrompt } from "@/components/admin/admin-ui";
import { AuditTable } from "@/components/admin/audit-table";
import { Meter } from "@/components/admin/charts";
import { CAMPAIGN_STATUS, ROLE_LABEL } from "@/components/admin/labels";
import { OrgBalance } from "@/components/admin/org-balance";
import { OrgStatusPill } from "@/components/admin/org-status";
import { StatusPill } from "@/components/calls/call-status";
import { StatTile, ValueColumns } from "@/components/charts/stats";
import { EmptyState } from "@/components/shell/app-shell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { textareaClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { fullDate, ms, num, rate, usd } from "@/lib/format";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useAdminOrg } from "@/lib/queries/admin";
import { qk } from "@/lib/queries/keys";

type Tab = "overview" | "members" | "agents" | "numbers" | "activity";

/** Org 360: everything about one customer on one page, and the platform admin's controls for it. */
export default function OrgDetailPage() {
  const { orgId } = useParams<{ orgId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [dialog, ask] = useReasonPrompt();
  const [tab, setTab] = useState<Tab>("overview");
  const [editing, setEditing] = useState(false);

  const { data: org, isLoading, error } = useAdminOrg(orgId);
  const refresh = () => qc.invalidateQueries({ queryKey: qk.admin.all });

  const update = useMutation({
    mutationFn: async (body: Schemas["OrgUpdate"]) =>
      unwrap(await api.PATCH("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } }, body })),
    onSuccess: () => {
      toast.success("Saved");
      setEditing(false);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async (body: Schemas["OrgDelete"]) =>
      unwrap(await api.DELETE("/v1/admin/orgs/{org_id}", { params: { path: { org_id: orgId } }, body })),
    onSuccess: () => {
      toast.success("Organization deleted. It can be restored for 30 days.");
      refresh();
      qc.invalidateQueries({ queryKey: qk.me });
    },
    onError: (e) => toast.error(e.message),
  });
  const restore = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/admin/orgs/{org_id}/restore", { params: { path: { org_id: orgId } } })),
    onSuccess: () => {
      toast.success("Restored. It stays suspended until you activate it.");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  if (error) {
    return <EmptyState title="Organization not found" description={error.message} action={<Button onClick={() => router.push("/admin/orgs")}>All organizations</Button>} />;
  }
  if (isLoading || !org) return <Skeleton className="h-96 rounded-xl" />;

  async function toggleSuspend() {
    if (!org) return;
    if (org.status !== "ACTIVE") return update.mutate({ status: "ACTIVE" });
    const ok = await confirm({
      title: `Suspend ${org.name}?`,
      description: "Its members and API keys are refused, incoming calls are rejected and its campaigns stop dialling. Activate it again at any time.",
      action: "Suspend",
    });
    if (ok) update.mutate({ status: "SUSPENDED" });
  }

  async function onDelete() {
    if (!org) return;
    const reason = await ask({
      title: `Delete ${org.name}?`,
      description: "It is suspended and hidden from its members now. Its agents, calls, recordings and numbers are erased for good after 30 days unless you restore it.",
      action: "Delete organization",
      destructive: true,
      confirmText: org.slug,
    });
    if (reason) remove.mutate({ reason, confirm_slug: org.slug });
  }

  function onSaveLimits(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    update.mutate({
      name: String(f.get("name")),
      concurrency_limit: Number(f.get("concurrency_limit")),
      retention_days: Number(f.get("retention_days")),
    });
  }

  const deleted = !!org.deleted_at;
  const purgeOn = org.deleted_at ? new Date(new Date(org.deleted_at).getTime() + 30 * 86_400_000) : null;

  return (
    <>
      {dialog}
      <Link href="/admin/orgs" className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-3.5" /> Organizations
      </Link>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-3xl font-extrabold tracking-tight">{org.name}</h1>
            <OrgStatusPill org={org} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            <span className="font-mono">{org.slug}</span> · customer since {fullDate(org.created_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {deleted ? (
            <Button onClick={() => restore.mutate()} disabled={restore.isPending}>
              <RotateCcw /> Restore
            </Button>
          ) : (
            <>
              <Button variant="outline" nativeButton={false} render={<Link href={`/orgs/${org.id}`} />}>
                <ExternalLink /> Open console
              </Button>
              <Button variant="outline" onClick={() => setEditing(true)}>
                <Pencil /> Edit limits
              </Button>
              <Button variant="outline" onClick={toggleSuspend} disabled={update.isPending}>
                {org.status === "ACTIVE" ? "Suspend" : "Activate"}
              </Button>
              <Button variant="destructive" onClick={onDelete}>
                <Trash2 /> Delete
              </Button>
            </>
          )}
        </div>
      </div>

      {deleted && purgeOn && (
        <Alert variant="destructive" className="mb-6">
          <AlertDescription>
            Deleted <TimeAgo date={org.deleted_at!} />. Everything is erased for good on {purgeOn.toLocaleDateString(undefined, { dateStyle: "medium" })} unless
            you restore it.
          </AlertDescription>
        </Alert>
      )}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
        <div className="rounded-xl border bg-card p-4 xl:col-span-2">
          <div className="text-sm text-muted-foreground">Phone lines in use</div>
          <div className="mt-1.5 font-heading text-3xl font-extrabold tracking-tight tabular-nums">
            {org.live_calls} <span className="text-lg font-semibold text-muted-foreground">of {org.concurrency_limit}</span>
          </div>
          <div className="mt-2">
            <Meter value={org.live_calls} max={org.concurrency_limit} label="Calls running against this organization's limit" />
          </div>
        </div>
        <StatTile label="Calls (30 d)" value={num(org.calls_30d)} hint={org.last_call_at ? <>last <TimeAgo date={org.last_call_at} /></> : "no calls yet"} />
        <StatTile label="Minutes (30 d)" value={num(org.minutes_30d, 1)} hint={`${usd(org.cost_30d)} provider cost`} />
        <StatTile
          label="Failed (7 d)"
          value={<span className={cn((org.failure_rate_7d ?? 0) >= 0.25 && "text-destructive")}>{rate(org.failure_rate_7d)}</span>}
          hint="of finished phone calls"
        />
        <StatTile
          label="Reply time (95%)"
          value={<span className={cn((org.p95_reply_ms_30d ?? 0) > 2000 && "text-destructive")}>{ms(org.p95_reply_ms_30d)}</span>}
          hint="last 30 days"
        />
      </div>

      <Segmented
        label="Sections"
        className="mb-4"
        value={tab}
        onChange={setTab}
        options={[
          { value: "overview", label: "Overview" },
          { value: "members", label: `Members (${org.members})` },
          { value: "agents", label: `Agents (${org.agents})` },
          { value: "numbers", label: "Billing, numbers & campaigns" },
          { value: "activity", label: "Activity" },
        ]}
      />

      {tab === "overview" && <Overview org={org} onSaveNotes={(notes) => update.mutate({ notes })} saving={update.isPending} />}
      {tab === "members" && <Members org={org} />}
      {tab === "agents" && <Agents org={org} />}
      {tab === "numbers" && <NumbersAndCampaigns org={org} />}
      {tab === "activity" && (
        <Card className="overflow-hidden p-0">
          <AuditTable rows={org.recent_audit} showOrg={false} empty="No recorded changes yet." />
          <div className="border-t px-4 py-3 text-right text-sm">
            <Link href={`/admin/audit?org_id=${org.id}`} className="text-primary hover:underline">
              Full audit log for {org.name}
            </Link>
          </div>
        </Card>
      )}

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent className="sm:max-w-md">
          <form onSubmit={onSaveLimits} className="space-y-4">
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">Edit {org.name}</DialogTitle>
              <DialogDescription>Changes apply at once and are recorded in the audit log.</DialogDescription>
            </DialogHeader>
            <div className="space-y-1">
              <Label htmlFor="org-name">Name</Label>
              <Input id="org-name" name="name" defaultValue={org.name} required minLength={2} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="org-lines">Concurrent calls</Label>
                <Input id="org-lines" name="concurrency_limit" type="number" min={1} max={500} defaultValue={org.concurrency_limit} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="org-retention">Keep call content (days)</Label>
                <Input id="org-retention" name="retention_days" type="number" min={0} max={3650} defaultValue={org.retention_days} />
              </div>
            </div>
            <p className="text-xs text-muted-foreground">Retention 0 keeps transcripts and recordings until deleted.</p>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={update.isPending}>
                Save
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

type Org = Schemas["AdminOrgDetail"];

function Overview({ org, onSaveNotes, saving }: { org: Org; onSaveNotes: (notes: string) => void; saving: boolean }) {
  const [notes, setNotes] = useState(org.notes);
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card>
        <CardHeader>
          <CardTitle className="font-heading text-base">Minutes per day</CardTitle>
          <CardDescription>Billable minutes over the last 30 days</CardDescription>
        </CardHeader>
        <CardContent>
          <ValueColumns
            data={org.usage.map((d) => ({ day: d.day, value: d.minutes, note: `${d.calls} calls, ${d.connected} connected` }))}
            days={30}
            format={(v) => `${num(v, 1)} min`}
            label="Billable minutes per day for the last 30 days"
          />
        </CardContent>
      </Card>
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle className="font-heading text-base">Setup</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-4">
              <Field label="Call content kept">{org.retention_days ? `${org.retention_days} days` : "Until deleted"}</Field>
              <Field label="Phone numbers">{org.numbers}</Field>
              <Field label="Active API keys">{org.api_keys_active}</Field>
              <Field label="Webhooks">
                {org.webhook_count}
                {org.webhook_failures_7d > 0 && <span className="ml-1 text-destructive">· {org.webhook_failures_7d} failed (7 d)</span>}
              </Field>
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="font-heading text-base">Internal notes</CardTitle>
            <CardDescription>Only platform admins see these.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <textarea
              aria-label="Internal notes"
              className={textareaClass}
              rows={5}
              maxLength={5000}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Contract, contacts, history…"
            />
            <div className="flex justify-end">
              <Button size="sm" disabled={saving || notes === org.notes} onClick={() => onSaveNotes(notes)}>
                Save notes
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Members({ org }: { org: Org }) {
  return (
    <Card className="overflow-hidden p-0">
      <Table>
        <TableHeader>
          <TableRow className="bg-muted/40 hover:bg-muted/40">
            <TableHead className="pl-4">Person</TableHead>
            <TableHead>Role</TableHead>
            <TableHead>Account</TableHead>
            <TableHead className="pr-4">Last sign-in</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {org.members_list.map((m) => (
            <TableRow key={m.user_id}>
              <TableCell className="pl-4">
                <Link href={`/admin/users?user=${m.user_id}`} className="font-medium hover:text-primary">
                  {m.full_name || m.email}
                </Link>
                {m.full_name && <div className="text-xs text-muted-foreground">{m.email}</div>}
              </TableCell>
              <TableCell>{ROLE_LABEL[m.role] ?? m.role}</TableCell>
              <TableCell>{m.is_active ? <StatusPill tone="success">Active</StatusPill> : <StatusPill tone="danger">Disabled</StatusPill>}</TableCell>
              <TableCell className="pr-4 text-muted-foreground">{m.last_login_at ? <TimeAgo date={m.last_login_at} /> : "Never"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <div className="border-t px-4 py-3 text-right text-sm">
        <Link href={`/orgs/${org.id}/team`} className="text-primary hover:underline">
          Add or change members in the organization&apos;s console
        </Link>
      </div>
    </Card>
  );
}

function Agents({ org }: { org: Org }) {
  if (org.agents_list.length === 0) return <EmptyState title="No agents yet" description="The organization has not built an agent." />;
  return (
    <Card className="overflow-hidden p-0">
      <Table>
        <TableHeader>
          <TableRow className="bg-muted/40 hover:bg-muted/40">
            <TableHead className="pl-4">Agent</TableHead>
            <TableHead className="text-right">Calls 30 d</TableHead>
            <TableHead className="text-right">Reply (95%)</TableHead>
            <TableHead className="pr-4 text-right">Failed</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {org.agents_list.map((a) => (
            <TableRow key={a.id}>
              <TableCell className="pl-4">
                <Link href={`/orgs/${org.id}/agents/${a.id}`} className="font-medium hover:text-primary">
                  {a.name}
                </Link>
              </TableCell>
              <TableCell className="text-right tabular-nums">{num(a.calls_30d)}</TableCell>
              <TableCell className={cn("text-right tabular-nums", (a.p95_reply_ms ?? 0) > 2000 && "text-destructive")}>{ms(a.p95_reply_ms)}</TableCell>
              <TableCell className={cn("pr-4 text-right tabular-nums", (a.failure_rate ?? 0) >= 0.25 && "text-destructive")}>{rate(a.failure_rate)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Card>
  );
}

function NumbersAndCampaigns({ org }: { org: Org }) {
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="lg:col-span-2">
        <OrgBalance orgId={org.id} />
      </div>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="font-heading text-base">Phone numbers</CardTitle>
          <Link href="/admin/numbers" className="text-sm text-primary hover:underline">
            Number pool
          </Link>
        </CardHeader>
        <CardContent>
          {org.numbers_list.length === 0 ? (
            <p className="text-sm text-muted-foreground">No numbers assigned. Assign one from the number pool.</p>
          ) : (
            <ul className="divide-y">
              {org.numbers_list.map((n) => (
                <li key={n.id} className="flex items-center justify-between py-2.5 text-sm">
                  <span className="font-mono">{n.e164}</span>
                  <span className="text-muted-foreground">{n.agent_name ? `Answered by ${n.agent_name}` : "No agent answering"}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="font-heading text-base">Campaigns</CardTitle>
          <Link href="/admin/campaigns" className="text-sm text-primary hover:underline">
            All campaigns
          </Link>
        </CardHeader>
        <CardContent>
          {org.campaigns_list.length === 0 ? (
            <p className="text-sm text-muted-foreground">No campaigns.</p>
          ) : (
            <ul className="divide-y">
              {org.campaigns_list.map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <Link href={`/orgs/${org.id}/campaigns/${c.id}`} className="truncate font-medium hover:text-primary">
                    {c.name}
                  </Link>
                  <StatusPill tone={CAMPAIGN_STATUS[c.status].tone} live={c.status === "RUNNING"}>
                    {CAMPAIGN_STATUS[c.status].label}
                  </StatusPill>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
