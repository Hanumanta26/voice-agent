"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, History, Monitor, Moon, Palette, ShieldCheck, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore, type ReactNode } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { fullDate, humanize, timeAgo } from "@/lib/format";
import { useMyRole, useOrgId } from "@/lib/hooks";

// True only after hydration, so the theme switch does not render a guess on the server.
const useMounted = () =>
  useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

export default function SettingsPage() {
  const confirm = useConfirm();
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canAdmin = role === "OWNER" || role === "ADMIN";
  const qc = useQueryClient();
  const { theme, setTheme } = useTheme();
  const mounted = useMounted();

  const { data: org } = useQuery({
    queryKey: ["org", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });
  const setRetention = useMutation({
    mutationFn: async (retention_days: number) =>
      unwrap(await api.PUT("/v1/orgs/{org_id}/retention", { params: { path: { org_id: orgId } }, body: { retention_days } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["org", orgId] });
      toast.success("Retention saved");
    },
    onError: (e) => toast.error(e.message),
  });

  const { data: logs, isLoading: logsLoading } = useQuery({
    queryKey: ["audit", orgId],
    enabled: canAdmin,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/audit-logs", { params: { path: { org_id: orgId }, query: { limit: 100 } } })),
  });

  return (
    <>
      <PageHeader title="Settings" description="Your organization, how long call data is kept, and who changed what." />
      <div className="max-w-4xl space-y-6">
        <Section icon={Building2} title="Organization" description="Set by the platform. Ask us to change the name or the call limit.">
          {org ? (
            <dl className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
              <Item label="Name">{org.name}</Item>
              <Item label="Slug">
                <span className="font-mono">{org.slug}</span>
              </Item>
              <Item label="Status">{humanize(org.status.toLowerCase())}</Item>
              <Item label="Calls at the same time">{org.concurrency_limit}</Item>
            </dl>
          ) : (
            <Skeleton className="h-12" />
          )}
        </Section>

        <Section
          icon={ShieldCheck}
          title="Data retention"
          description="After this many days, call transcripts, recordings, extracted answers and full phone numbers are erased. The call itself, its length and its usage stay."
        >
          {canAdmin ? (
            <form
              key={org?.retention_days}
              className="flex flex-wrap items-end gap-3"
              onSubmit={async (e) => {
                e.preventDefault();
                const days = Number(new FormData(e.currentTarget).get("days"));
                if (
                  days > 0 &&
                  !(await confirm({
                    title: `Erase call content older than ${days} days?`,
                    description:
                      "Transcripts, recordings and summaries older than this are erased now and every night. This cannot be undone.",
                    action: "Erase and save",
                  }))
                )
                  return;
                setRetention.mutate(days);
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="days">Keep call content for</Label>
                <div className="flex items-center gap-2">
                  <Input
                    id="days"
                    name="days"
                    type="number"
                    min={0}
                    max={3650}
                    defaultValue={org?.retention_days ?? 0}
                    className="h-9 w-28"
                    aria-describedby="days-help"
                  />
                  <span className="text-sm text-muted-foreground">days</span>
                </div>
              </div>
              <Button type="submit" disabled={setRetention.isPending}>
                Save
              </Button>
              <p id="days-help" className="w-full text-xs text-muted-foreground">
                0 keeps everything until you delete it.
              </p>
            </form>
          ) : (
            <p className="text-sm">{org?.retention_days ? `${org.retention_days} days` : "Kept until deleted"}</p>
          )}
        </Section>

        <Section icon={Palette} title="Appearance" description="Only for you, on this browser.">
          {mounted ? (
            <Segmented
              role="radiogroup"
              label="Theme"
              value={theme ?? "system"}
              onChange={setTheme}
              options={[
                { value: "light", label: <><Sun className="size-4" /> Light</> },
                { value: "dark", label: <><Moon className="size-4" /> Dark</> },
                { value: "system", label: <><Monitor className="size-4" /> Match system</> },
              ]}
            />
          ) : (
            <Skeleton className="h-9 w-72" />
          )}
        </Section>

        <Section
          icon={History}
          title="Audit log"
          description={canAdmin ? "The last 100 changes in this organization." : "Only owners and admins can see the audit log."}
        >
          {canAdmin && (
            <>
              {logsLoading && <Skeleton className="h-40" />}
              {logs?.length === 0 && <p className="text-sm text-muted-foreground">No changes yet.</p>}
              <ol className="relative space-y-4 border-l pl-5">
                {logs?.map((l) => (
                  <li key={l.id} className="relative text-sm">
                    <span className="absolute top-1.5 -left-[24.5px] size-2 rounded-full bg-primary ring-4 ring-card" />
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                      <span>
                        <span className="font-medium">{humanize(l.action.replaceAll(".", " "))}</span>
                        {l.target && <span className="text-muted-foreground"> · {l.target}</span>}
                      </span>
                      <time dateTime={l.created_at} title={fullDate(l.created_at)} className="text-xs text-muted-foreground">
                        {timeAgo(l.created_at)}
                      </time>
                    </div>
                    {Object.keys(l.details).length > 0 && (
                      <p className="mt-0.5 truncate font-mono text-xs text-muted-foreground" title={JSON.stringify(l.details)}>
                        {Object.entries(l.details)
                          .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
                          .join(" · ")}
                      </p>
                    )}
                  </li>
                ))}
              </ol>
            </>
          )}
        </Section>
      </div>
    </>
  );
}

function Section({
  icon: Icon,
  title,
  description,
  children,
}: {
  icon: typeof Building2;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-heading text-base">
          <Icon className="size-4 text-primary" /> {title}
        </CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Item({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 font-medium">{children}</dd>
    </div>
  );
}
