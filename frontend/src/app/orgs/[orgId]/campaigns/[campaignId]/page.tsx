"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowUpRight, Loader2, Pause, Play, Trash2, UploadCloud, Users, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type DragEvent } from "react";
import { toast } from "sonner";

import {
  CallingHours,
  CampaignStatusPill,
  CONTACT,
  ContactStatusPill,
  finishedCount,
  ProgressBar,
} from "@/components/campaigns/progress";
import { StatTile } from "@/components/charts/stats";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { fullDate, humanize } from "@/lib/format";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { canManageCampaigns } from "@/lib/hooks-campaigns";
import { cn } from "@/lib/utils";
import { useCampaign, useContacts } from "@/lib/queries/campaigns";
import { useAgents } from "@/lib/queries/agents";
import { qk } from "@/lib/queries/keys";

type ContactStatus = Schemas["ContactStatus"];
const FILTERS: (ContactStatus | "")[] = ["", "PENDING", "CALLING", "DONE", "EXHAUSTED", "DND", "SKIPPED"];

export default function CampaignPage() {
  const confirm = useConfirm();
  const orgId = useOrgId()!;
  const { campaignId } = useParams<{ campaignId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const canManage = canManageCampaigns(useMyRole(orgId));
  const [filter, setFilter] = useState<ContactStatus | "">("");
  const [dragging, setDragging] = useState(false);
  const path = { org_id: orgId, campaign_id: campaignId };

  const { data: campaign, error } = useCampaign(orgId, campaignId);
  const { data: contacts, isLoading: contactsLoading } = useContacts(orgId, campaignId, filter, { running: campaign?.status === "RUNNING" });
  const { data: agents } = useAgents(orgId);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: qk.campaigns.detail(orgId, campaignId) });
    qc.invalidateQueries({ queryKey: qk.campaigns.contacts(orgId, campaignId) });
    qc.invalidateQueries({ queryKey: qk.campaigns.list(orgId) });
  };

  const act = useMutation({
    mutationFn: async (action: "start" | "pause" | "cancel") => {
      const url = `/v1/orgs/{org_id}/campaigns/{campaign_id}/${action}` as const;
      return unwrap(await api.POST(url, { params: { path } }));
    },
    onSuccess: (_, action) => {
      toast.success({ start: "Campaign running", pause: "Campaign paused", cancel: "Campaign cancelled" }[action]);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  const upload = useMutation({
    mutationFn: async ({ csv, consentConfirmed }: { csv: string; consentConfirmed: boolean }) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/campaigns/{campaign_id}/contacts/import", {
          params: { path },
          body: { csv, consent_confirmed: consentConfirmed },
        }),
      ),
    onSuccess: (r) => {
      toast.success(`${r.added} added, ${r.duplicates} duplicate, ${r.dnd} on the do-not-call list`);
      if (r.no_consent) toast.warning(`${r.no_consent} without consent: added, but they won't be called`);
      r.rejected.slice(0, 3).forEach((m) => toast.error(m));
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/v1/orgs/{org_id}/campaigns/{campaign_id}", { params: { path } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.campaigns.list(orgId) });
      toast.success("Campaign deleted");
      router.push(`/orgs/${orgId}/campaigns`);
    },
    onError: (e) => toast.error(e.message),
  });

  async function pickFile(file: File | undefined) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      toast.error("Use a .csv file");
      return;
    }
    const csv = await file.text();
    // Consent is never assumed: without a consent column, the person uploading confirms it for the whole file.
    const header = csv.replace(/^\uFEFF/, "").split(/\r?\n/, 1)[0].toLowerCase();
    const hasConsentColumn = header.split(",").some((h) => h.trim().replace(/^"|"$/g, "") === "consent");
    let consentConfirmed = false;
    if (!hasConsentColumn) {
      consentConfirmed = await confirm({
        title: "Did everyone in this file agree to be called?",
        description:
          "The file has no consent column. Confirm only if every person in it agreed to get calls from you. Otherwise add a consent column (yes / no) and upload it again.",
        action: "Yes, they agreed",
      });
      if (!consentConfirmed) return;
    }
    upload.mutate({ csv, consentConfirmed });
  }

  const back = (
    <Link
      href={`/orgs/${orgId}/campaigns`}
      className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4" /> All campaigns
    </Link>
  );

  if (error) {
    return (
      <>
        {back}
        <Alert variant="destructive">
          <AlertTitle>Could not load this campaign</AlertTitle>
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      </>
    );
  }
  if (!campaign) {
    return (
      <>
        {back}
        <Skeleton className="mb-6 h-10 w-72" />
        <Skeleton className="h-48 rounded-xl" />
      </>
    );
  }

  const p = campaign.progress;
  const finished = finishedCount(p);
  const pct = p.total ? Math.round((finished / p.total) * 100) : 0;
  const open = campaign.status === "DRAFT" || campaign.status === "PAUSED" || campaign.status === "RUNNING";
  const reachRate = finished ? Math.round((p.done / finished) * 100) : null;
  const agent = agents?.find((a) => a.id === campaign.agent_id);

  return (
    <>
      {back}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-3xl font-extrabold tracking-tight">{campaign.name}</h1>
            <CampaignStatusPill status={campaign.status} />
          </div>
          <p className="mt-1.5 text-sm text-muted-foreground">
            Agent{" "}
            {agent ? (
              <Link href={`/orgs/${orgId}/agents/${agent.id}`} className="font-medium text-foreground hover:text-primary">
                {agent.name}
              </Link>
            ) : (
              "deleted"
            )}{" "}
            · {campaign.max_concurrency} calls at once · {campaign.max_attempts} attempts, {campaign.retry_delay_min} min apart
          </p>
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            {(campaign.status === "DRAFT" || campaign.status === "PAUSED") && (
              <Button size="lg" disabled={act.isPending || p.total === 0} onClick={() => act.mutate("start")}>
                <Play /> {campaign.status === "PAUSED" ? "Resume" : "Start calling"}
              </Button>
            )}
            {campaign.status === "RUNNING" && (
              <Button size="lg" variant="outline" disabled={act.isPending} onClick={() => act.mutate("pause")}>
                <Pause /> Pause
              </Button>
            )}
            {open && (
              <Button
                size="lg"
                variant="outline"
                disabled={act.isPending}
                onClick={async () =>
                  (await confirm({
                    title: "Cancel this campaign?",
                    description: "Contacts still waiting will not be called. Calls already made are kept.",
                    action: "Cancel campaign",
                  })) && act.mutate("cancel")
                }
              >
                <XCircle /> Cancel
              </Button>
            )}
            {campaign.status !== "RUNNING" && (
              <Button
                size="lg"
                variant="ghost"
                className="text-muted-foreground hover:text-destructive"
                disabled={remove.isPending}
                onClick={async () =>
                  (await confirm({
                    title: "Delete this campaign?",
                    description: "The campaign and its contact list are deleted. Past calls stay in the call log.",
                    action: "Delete campaign",
                  })) && remove.mutate()
                }
              >
                <Trash2 /> Delete
              </Button>
            )}
          </div>
        )}
      </div>

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Finished" value={`${pct}%`} hint={`${finished} of ${p.total} contacts`} />
        <StatTile
          label="Reached"
          value={p.done}
          hint={
            p.hand_to_sales || p.call_back || p.do_not_call
              ? `${p.hand_to_sales} for sales · ${p.call_back} callbacks · ${p.do_not_call} opted out`
              : reachRate != null
                ? `${reachRate}% of finished contacts`
                : undefined
          }
        />
        <StatTile
          label="On a call now"
          value={p.calling}
          tone={p.calling ? "live" : undefined}
          hint={`up to ${campaign.max_concurrency} at once`}
        />
        <StatTile label="Still waiting" value={p.pending} hint={p.dnd + p.skipped > 0 ? `${p.dnd + p.skipped} skipped by rules` : undefined} />
      </div>

      <Card className="mb-6">
        <CardContent className="space-y-6">
          <div>
            <div className="mb-3 flex items-baseline justify-between">
              <h2 className="font-heading text-base font-bold">Progress</h2>
              {campaign.status === "RUNNING" && <span className="text-xs text-muted-foreground">Updates every few seconds</span>}
            </div>
            <ProgressBar progress={p} legend />
          </div>
          <CallingHours start={campaign.window_start} end={campaign.window_end} timezone={campaign.timezone} />
        </CardContent>
      </Card>

      {canManage && open && (
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e: DragEvent<HTMLLabelElement>) => {
            e.preventDefault();
            setDragging(false);
            pickFile(e.dataTransfer.files[0]);
          }}
          className={cn(
            "mb-6 flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed px-6 py-7 text-center text-sm transition-colors hover:border-primary/50 hover:bg-primary/[0.03] has-focus-visible:ring-2 has-focus-visible:ring-ring",
            dragging && "border-primary bg-primary/[0.06]",
            upload.isPending && "pointer-events-none opacity-70",
          )}
        >
          {upload.isPending ? <Loader2 className="size-6 animate-spin text-primary" /> : <UploadCloud className="size-6 text-primary" />}
          <span className="font-medium">{upload.isPending ? "Importing contacts…" : "Drop a CSV of contacts here or click to choose"}</span>
          <span className="max-w-xl text-xs text-muted-foreground">
            Needs a header row with a <code>phone</code> column (Indian mobiles). <code>name</code> and <code>consent</code>{" "}
            (yes/no) are special; every other column becomes a {"{variable}"} the agent can use.
          </span>
          <input
            type="file"
            accept=".csv,text/csv"
            className="sr-only"
            disabled={upload.isPending}
            onChange={(e) => {
              pickFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
      )}

      <Card className="overflow-hidden p-0">
        <CardHeader className="flex flex-col gap-3 border-b px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="flex items-center gap-2 font-heading text-base">
            <Users className="size-4 text-muted-foreground" /> Contacts
          </CardTitle>
          <Segmented
            label="Filter by status"
            value={filter}
            onChange={setFilter}
            options={FILTERS.map((f) => ({ value: f, label: f ? CONTACT[f].label : "All" }))}
          />
        </CardHeader>
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-4">Phone</TableHead>
              <TableHead>Name</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Attempts</TableHead>
              <TableHead className="hidden md:table-cell">Last result</TableHead>
              <TableHead>Next action</TableHead>
              <TableHead className="pr-4" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {contactsLoading &&
              Array.from({ length: 4 }, (_, i) => (
                <TableRow key={i}>
                  <TableCell colSpan={7} className="px-4">
                    <Skeleton className="h-5" />
                  </TableCell>
                </TableRow>
              ))}
            {contacts?.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} className="py-10 text-center text-sm text-muted-foreground">
                  {filter ? "No contacts with this status." : "No contacts yet. Upload a CSV above."}
                </TableCell>
              </TableRow>
            )}
            {contacts?.map((c) => (
              <TableRow key={c.id}>
                <TableCell className="pl-4 font-mono text-xs">{c.phone}</TableCell>
                <TableCell>{c.name || <span className="text-muted-foreground">—</span>}</TableCell>
                <TableCell>
                  <ContactStatusPill status={c.status} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {c.attempts}
                  <span className="text-muted-foreground">/{campaign.max_attempts}</span>
                </TableCell>
                <TableCell className="hidden text-muted-foreground md:table-cell">
                  {c.last_result ? humanize(c.last_result) : "—"}
                </TableCell>
                <TableCell>
                  <NextAction action={c.next_action ?? ""} at={c.status === "PENDING" ? c.next_attempt_at : null} />
                </TableCell>
                <TableCell className="pr-4 text-right">
                  {c.last_call_id && (
                    <Link
                      href={`/orgs/${orgId}/calls/${c.last_call_id}`}
                      className="inline-flex items-center gap-0.5 text-sm font-medium text-primary hover:underline"
                    >
                      Call <ArrowUpRight className="size-3.5" />
                    </Link>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {contacts && contacts.length >= 100 && (
          <p className="border-t px-4 py-3 text-xs text-muted-foreground">Showing the first 100 contacts. Filter by status to see others.</p>
        )}
      </Card>
    </>
  );
}

// What happens next with a person the campaign reached (decided from the call's outcome once it is analysed).
const NEXT_ACTION: Record<string, { label: string; className: string }> = {
  hand_to_sales: { label: "Hand to sales", className: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" },
  call_back: { label: "Call back", className: "bg-sky-500/10 text-sky-700 dark:text-sky-400" },
  do_not_call: { label: "Do not call", className: "bg-rose-500/10 text-rose-700 dark:text-rose-400" },
  closed: { label: "Closed", className: "bg-muted text-muted-foreground" },
  review: { label: "Review", className: "bg-amber-500/10 text-amber-700 dark:text-amber-400" },
};

function NextAction({ action, at }: { action: string; at?: string | null }) {
  const a = NEXT_ACTION[action];
  if (!a) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="inline-flex flex-col gap-0.5">
      <span className={cn("w-fit rounded-full px-2 py-0.5 text-xs font-medium", a.className)}>{a.label}</span>
      {action === "call_back" && at && <span className="text-xs text-muted-foreground">{fullDate(at)}</span>}
    </span>
  );
}
