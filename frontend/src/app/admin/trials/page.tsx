"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ConfirmProvider, useConfirm } from "@/components/ui/confirm";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { toast } from "sonner";
import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { useAppQuery } from "@/lib/queries/use-app-query";
import { useNow } from "@/lib/clock";
import { Skeleton } from "@/components/ui/skeleton";

type Row = Schemas["TrialRow"];
const minutes = (s: number) => (s / 60).toFixed(s % 60 ? 1 : 0);

// The answer to "What will you use the agent for?" on the setup form.
const USE_CASE_LABELS: Record<string, string> = {
  sales: "Sales",
  support: "Customer support",
  booking: "Appointments",
  reminders: "Reminders and collections",
  screening: "Hiring",
  other: "Something else",
};

export default function Trials() {
  const confirm = useConfirm();
  const query = useAppQuery({
    queryKey: ["admin-trials"],
    queryFn: async () => unwrap(await api.GET("/v1/admin/trials")),
    refetchInterval: 15000,
  });
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [editingDefaults, setEditingDefaults] = useState(false);
  const now = useNow();
  const controls = useMutation({
    mutationFn: async (body: Schemas["Switches"]) =>
      unwrap(await api.PATCH("/v1/admin/trials/controls", { body })),
    onSuccess: () => query.refetch(),
  });
  const data = query.data;
  const shown = data?.trials.filter((t) =>
    `${t.user} ${t.name} ${t.workspace} ${t.use_case} ${t.business_description}`
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  ) ?? [];
  const header = <PageHeader title="Trials and credit" description="Manage trial accounts, free call credit and public access." />;
  if (!data) {
    return <>{header}{query.isError
      ? <LoadError title="Trial accounts couldn’t load." retry={() => void query.refetch()} />
      : <Skeleton className="h-64 rounded-xl" />}</>;
  }
  return (
    <>
      {header}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="space-y-3 rounded-xl border bg-card p-5">
          <h2 className="font-semibold">Free credit for new sign-ups</h2>
          <p className="text-sm text-muted-foreground">
            Each new Google sign-up gets this. Users who already signed up keep
            what they were given.
          </p>
          <p className="text-sm"><strong>{data.free_minutes} minutes</strong> valid for {data.free_days} days</p>
          <Dialog open={editingDefaults} onOpenChange={(open) => {
            if (!controls.isPending) {
              controls.reset();
              setEditingDefaults(open);
            }
          }}>
            <DialogTrigger render={<Button variant="outline" disabled={controls.isPending} />}>Edit sign-up credit</DialogTrigger>
            <DialogContent>
              <DialogHeader className="pr-8">
                <DialogTitle>Edit sign-up credit</DialogTitle>
                <DialogDescription>Set the allowance for future Google sign-ups.</DialogDescription>
              </DialogHeader>
              <form className="grid gap-4" onSubmit={(e) => {
                e.preventDefault();
                const form = new FormData(e.currentTarget);
                const minutes = Number(form.get("minutes"));
                const days = Number(form.get("days"));
                controls.mutate({
                  signup_seconds: minutes * 60,
                  signup_days: days,
                  reason: `Free credit for new sign-ups: ${minutes} minutes, ${days} days`,
                }, { onSuccess: () => {
                  setEditingDefaults(false);
                  toast.success("Sign-up credit updated");
                } });
              }}>
                <label className="grid gap-1">Minutes
                  <Input name="minutes" type="number" min={0} max={1440} required defaultValue={data.free_minutes} />
                </label>
                <label className="grid gap-1">Days to use them
                  <Input name="days" type="number" min={1} max={365} required defaultValue={data.free_days} />
                </label>
                {controls.error && <p role="alert" className="text-destructive">{controls.error.message}</p>}
                <DialogFooter>
                  <DialogClose render={<Button type="button" variant="outline" disabled={controls.isPending} />}>Cancel</DialogClose>
                  <Button type="submit" disabled={controls.isPending}>Save</Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </section>
        <section className="space-y-3 rounded-xl border bg-card p-5">
          <h2 className="font-semibold">Public access</h2>
          <p className="text-sm">
            <strong>
              {(data.today_seconds / 60).toFixed(1)} of {data.cap_seconds / 60}
            </strong>{" "}
            shared trial minutes used today
          </p>
          {data.today_seconds >= 0.8 * data.cap_seconds && (
            <p role="alert" className="text-sm text-destructive">
              The daily allowance has reached 80%.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["signup_enabled", "Sign-up", data.signup],
                ["demo_enabled", "Demo", data.demo],
                ["calls_enabled", "Trial and demo calls", data.calls_enabled],
              ] as const
            ).map(([key, label, enabled]) => (
              <Button
                key={key}
                variant="outline"
                disabled={controls.isPending}
                onClick={async () => {
                  const action = enabled ? `Pause ${label.toLowerCase()}` : `Turn on ${label.toLowerCase()}`;
                  if (enabled && !(await confirm({
                    title: `${action}?`,
                    description: "This setting applies across the platform.",
                    action,
                  }))) return;
                  controls.mutate({
                    [key]: !enabled,
                    reason: `${enabled ? "Pause" : "Resume"} ${label.toLowerCase()} from trial controls`,
                  });
                }}
              >
                {label}: {enabled ? "on — pause" : "off — turn on"}
              </Button>
            ))}
          </div>
        </section>
      </div>
      <section className="my-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        {Object.entries({
          "Trial sign-ups": data.signups,
          "Made a first call": data.first_calls,
          "Approved as customers": data.approvals,
          "Demo calls": data.demo_calls,
        }).map(([k, v]) => (
          <div key={k} className="rounded-xl border bg-card p-4">
            <p className="text-sm text-muted-foreground">{k}</p>
            <strong className="text-2xl">{v}</strong>
          </div>
        ))}
      </section>
      {!editingDefaults && controls.error && <p role="alert">{controls.error.message}</p>}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Trial users <span className="ml-1 text-sm font-normal text-muted-foreground">{shown.length} of {data.trials.length}</span></h2>
        <Input
          className="max-w-xs"
          type="search"
          aria-label="Search trial users"
          placeholder="Search name, email or workspace"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-left text-sm">
          <thead className="bg-muted/40">
            <tr>
              <th scope="col" className="p-3 font-medium">User</th>
              <th scope="col" className="hidden p-2 font-medium xl:table-cell">Joined</th>
              <th scope="col" className="p-2 font-medium">Credit used</th>
              <th scope="col" className="hidden p-2 font-medium lg:table-cell">Days left</th>
              <th scope="col" className="hidden p-2 font-medium xl:table-cell">Calls</th>
              <th scope="col" className="hidden p-2 font-medium xl:table-cell">Last sign-in</th>
              <th scope="col" className="hidden p-2 font-medium lg:table-cell">Status</th>
              <th scope="col" className="p-2"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((t) => {
              const used = Math.min(
                1,
                t.seconds_used / Math.max(1, t.seconds_limit),
              );
              const days = t.trial_ends_at
                ? Math.ceil((Date.parse(t.trial_ends_at) - now) / 86400000)
                : null;
              const remaining = !now || days === null ? "—" : days > 0 ? days : "Ended";
              const status = t.status === "ACTIVE"
                ? <Badge variant="secondary">Active</Badge>
                : <Badge variant="destructive">Blocked</Badge>;
              return (
                <tr
                  key={t.id}
                  className={`border-t ${t.id === selected ? "bg-muted/40" : ""}`}
                >
                  <td className="p-3 wrap-anywhere">
                    <div className="font-semibold">{t.name || t.user}</div>
                    <div className="text-xs text-muted-foreground">
                      {t.name && t.user}{" "}
                      {t.google && <Badge variant="outline" className="hidden sm:inline-flex">Google</Badge>}
                    </div>
                    {t.onboarded ? (
                      <div className="mt-1 text-xs" title={t.business_description || undefined}>
                        <span className="font-medium">{t.workspace}</span>
                        {[USE_CASE_LABELS[t.use_case] ?? t.use_case, t.company_size && `${t.company_size} people`, t.job_title, t.phone, t.website]
                          .filter(Boolean)
                          .map((part) => <span key={String(part)} className="text-muted-foreground"> · {part}</span>)}
                      </div>
                    ) : (
                      <Badge variant="outline" className="mt-1">Setup not finished</Badge>
                    )}
                    <div className="mt-1 lg:hidden">{status}</div>
                  </td>
                  <td className="hidden p-2 xl:table-cell">{new Date(t.created_at).toLocaleDateString()}</td>
                  <td className="p-2 sm:min-w-32">
                    <span className="tabular-nums">{minutes(t.seconds_used)} / {minutes(t.seconds_limit)} min</span>
                    <div className="mt-1 h-1.5 rounded bg-muted">
                      <div
                        className={`h-1.5 rounded ${used >= 0.9 ? "bg-destructive" : "bg-primary"}`}
                        style={{ width: `${used * 100}%` }}
                      />
                    </div>
                    <div className="mt-1 text-xs text-muted-foreground lg:hidden">{typeof remaining === "number" ? `${remaining} days left` : remaining}</div>
                  </td>
                  <td className="hidden p-2 lg:table-cell">{remaining}</td>
                  <td className="hidden p-2 xl:table-cell">{t.calls}</td>
                  <td className="hidden p-2 xl:table-cell">
                    {t.last_login
                      ? new Date(t.last_login).toLocaleString()
                      : "—"}
                  </td>
                  <td className="hidden p-2 lg:table-cell">{status}</td>
                  <td className="p-2 text-right">
                    <Dialog open={selected === t.id} onOpenChange={(open) => setSelected(open ? t.id : "")}>
                      <DialogTrigger render={<Button size="sm" variant="outline" />} aria-label={`Manage credit for ${t.user}`}>
                        Manage
                      </DialogTrigger>
                      <DialogContent className="sm:max-w-xl">
                        <ConfirmProvider>
                          <Manage row={t} onDone={() => void query.refetch()} onClose={() => setSelected((id) => id === t.id ? "" : id)} />
                        </ConfirmProvider>
                      </DialogContent>
                    </Dialog>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!shown.length && (
          <p className="p-5 text-center text-sm text-muted-foreground">
            No trial users{search ? " match this search" : " yet"}.
          </p>
        )}
      </div>
    </>
  );
}

function Manage({
  row,
  onDone,
  onClose,
}: {
  row: Row;
  onDone: () => void;
  onClose: () => void;
}) {
  const confirm = useConfirm();
  const [add, setAdd] = useState(30);
  const [days, setDays] = useState(0);
  const [reason, setReason] = useState("");
  const history = useAppQuery({
    queryKey: ["admin-trial-history", row.id],
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/admin/trials/{org_id}/history", {
          params: { path: { org_id: row.id } },
        }),
      ),
  });
  const act = useMutation({
    mutationFn: async (
      body: Pick<Schemas["TrialAction"], "action" | "reason"> & {
        seconds?: number;
        days?: number;
      },
    ) =>
      unwrap(
        await api.POST("/v1/admin/trials/{org_id}", {
          params: { path: { org_id: row.id } },
          body: { seconds: 0, days: 0, ...body },
        }),
      ),
    onSuccess: (_, body) => {
      setReason("");
      onDone();
      void history.refetch();
      toast.success({
        credit: "Trial credit updated",
        extend: "Trial extended",
        block: "Trial blocked",
        unblock: "Trial unblocked",
        approve: "Customer approved",
      }[body.action]);
      if (body.action === "approve") onClose();
    },
  });
  const who = row.name || row.user;
  const left = Math.max(0, row.seconds_limit - row.seconds_used);
  const credit = (seconds: number, extraDays = 0) =>
    act.mutate({
      action: "credit",
      seconds,
      days: extraDays,
      reason:
        reason.trim() ||
        [
          seconds &&
            `${seconds > 0 ? "Added" : "Removed"} ${Math.abs(seconds) / 60} minutes`,
          extraDays && `${extraDays} more days`,
        ]
          .filter(Boolean)
          .join(", "),
    });
  return (
    <>
      <DialogHeader className="min-w-0 break-words pr-8">
        <DialogTitle>Manage credit for {who}</DialogTitle>
        <DialogDescription>
          {row.user} · {row.workspace} · {minutes(left)} of{" "}
          {minutes(row.seconds_limit)} minutes left
        </DialogDescription>
      </DialogHeader>
      <dl className="grid grid-cols-2 gap-3 rounded-lg border bg-muted/40 p-3 text-sm sm:grid-cols-3">
        <div><dt className="text-xs text-muted-foreground">Joined</dt><dd>{new Date(row.created_at).toLocaleDateString()}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Last sign-in</dt><dd>{row.last_login ? new Date(row.last_login).toLocaleDateString() : "—"}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Calls</dt><dd>{row.calls}</dd></div>
      </dl>
      <label className="block text-sm">
        Note for the audit log (optional)
        <Input
          value={reason}
          maxLength={500}
          onChange={(e) => setReason(e.target.value)}
          placeholder="e.g. Sales call booked, extra time to evaluate"
        />
      </label>
      <div className="space-y-2">
        <h3 className="font-medium">Give more credit</h3>
        <div className="flex flex-wrap gap-2">
          {[15, 30, 60, 120].map((m) => (
            <Button
              key={m}
              variant="outline"
              disabled={act.isPending}
              onClick={() => credit(m * 60)}
            >
              +{m} min
            </Button>
          ))}
          <Button
            variant="outline"
            disabled={act.isPending}
            onClick={() => credit(0, 14)}
          >
            +14 days
          </Button>
        </div>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            credit(add * 60, days);
          }}
        >
          <label className="text-sm">
            Minutes (negative takes back)
            <Input
              type="number"
              min={-1440}
              max={1440}
              value={add}
              onChange={(e) => setAdd(Number(e.target.value))}
            />
          </label>
          <label className="text-sm">
            Extra days
            <Input
              type="number"
              min={0}
              max={365}
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            />
          </label>
          <Button type="submit" disabled={act.isPending || (!add && !days)}>Apply</Button>
        </form>
      </div>
      <div className="flex flex-wrap gap-2 border-t pt-4">
        {row.status === "ACTIVE" ? (
          <Button
            variant="destructive"
            disabled={act.isPending}
            onClick={async () => {
              if (
                await confirm({
                  title: `Block ${who}?`,
                  description:
                    "Their calls stop now and they cannot open the workspace until you unblock it.",
                  action: "Block",
                })
              )
                act.mutate({
                  action: "block",
                  reason: reason.trim() || "Blocked from trials page",
                });
            }}
          >
            Block
          </Button>
        ) : (
          <Button
            variant="outline"
            disabled={act.isPending}
            onClick={() =>
              act.mutate({
                action: "unblock",
                reason: reason.trim() || "Unblocked from trials page",
              })
            }
          >
            Unblock
          </Button>
        )}
        <Button
          disabled={act.isPending}
          onClick={async () => {
            if (
              await confirm({
                title: `Approve ${who} as a customer?`,
                description:
                  "The trial limits go away: no minute cap, phone calls, numbers, campaigns, knowledge and team. They then appear under Organizations instead of here.",
                action: "Approve",
                destructive: false,
              })
            )
              act.mutate({
                action: "approve",
                reason: reason.trim() || "Approved as customer",
              });
          }}
        >
          Approve as customer
        </Button>
      </div>
      {act.error && (
        <p role="alert" className="text-sm text-destructive">
          {act.error.message}
        </p>
      )}
      <div className="border-t pt-4">
        <h3 className="mb-2 font-medium">History</h3>
        {history.isPending && <p className="text-sm text-muted-foreground">Loading history…</p>}
        {history.error && <p role="alert" className="text-sm text-destructive">{history.error.message}</p>}
        <ul className="space-y-1 text-sm">
          {history.data?.map((h, i) => (
            <li key={i}>
              <span className="text-muted-foreground">
                {new Date(h.at).toLocaleString()}
              </span>{" "}
              · <strong>{describe(h)}</strong>
              {h.by && ` by ${h.by}`}
              {h.reason && (
                <span className="text-muted-foreground"> — {h.reason}</span>
              )}
            </li>
          ))}
          {history.data && !history.data.length && (
            <li className="text-muted-foreground">No changes yet.</li>
          )}
        </ul>
      </div>
    </>
  );
}

function describe(h: Schemas["CreditEvent"]): string {
  const parts = [
    h.seconds
      ? `${h.seconds > 0 ? "+" : "−"}${Math.abs(h.seconds) / 60} min`
      : "",
    h.days ? `+${h.days} days` : "",
  ].filter(Boolean);
  if (h.action === "started")
    return `Signed up with ${parts.join(", ") || "free credit"}`;
  if (h.action === "credit" || h.action === "extend")
    return `Credit ${parts.join(", ")}`;
  return (
    { block: "Blocked", unblock: "Unblocked", approve: "Approved as customer" }[
      h.action
    ] ?? h.action
  );
}
