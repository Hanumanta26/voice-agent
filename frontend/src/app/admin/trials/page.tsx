"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useConfirm } from "@/components/ui/confirm";
import { PageHeader } from "@/components/shell/app-shell";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { useAppQuery } from "@/lib/queries/use-app-query";
import { useNow } from "@/lib/clock";

type Row = Schemas["TrialRow"];
const minutes = (s: number) => (s / 60).toFixed(s % 60 ? 1 : 0);

export default function Trials() {
  const query = useAppQuery({
    queryKey: ["admin-trials"],
    queryFn: async () => unwrap(await api.GET("/v1/admin/trials")),
    refetchInterval: 15000,
  });
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [free, setFree] = useState<{ minutes: number; days: number } | null>(
    null,
  );
  const now = useNow();
  const controls = useMutation({
    mutationFn: async (body: Schemas["Switches"]) =>
      unwrap(await api.PATCH("/v1/admin/trials/controls", { body })),
    onSuccess: () => {
      setFree(null);
      void query.refetch();
    },
  });
  const data = query.data;
  if (!data) return <p>{query.error?.message || "Loading trials…"}</p>;
  const shown = data.trials.filter((t) =>
    `${t.user} ${t.name} ${t.workspace}`
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const current = data.trials.find((t) => t.id === selected);
  const freeForm = free ?? { minutes: data.free_minutes, days: data.free_days };
  return (
    <>
      <PageHeader
        title="Trials and credit"
        description="Everyone who signs up gets free call minutes. Give more, block or approve a user here."
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="space-y-3 rounded-xl border p-5">
          <h2 className="font-semibold">Free credit for new sign-ups</h2>
          <p className="text-sm text-muted-foreground">
            Each new Google sign-up gets this. Users who already signed up keep
            what they were given.
          </p>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              controls.mutate({
                signup_seconds: freeForm.minutes * 60,
                signup_days: freeForm.days,
                reason: `Free credit for new sign-ups: ${freeForm.minutes} minutes, ${freeForm.days} days`,
              });
            }}
          >
            <label className="text-sm">
              Minutes
              <Input
                type="number"
                min={0}
                max={1440}
                required
                value={freeForm.minutes}
                onChange={(e) =>
                  setFree({ ...freeForm, minutes: Number(e.target.value) })
                }
              />
            </label>
            <label className="text-sm">
              Days to use them
              <Input
                type="number"
                min={1}
                max={365}
                required
                value={freeForm.days}
                onChange={(e) =>
                  setFree({ ...freeForm, days: Number(e.target.value) })
                }
              />
            </label>
            <Button disabled={controls.isPending || !free}>Save</Button>
          </form>
        </section>
        <section className="space-y-3 rounded-xl border p-5">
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
                onClick={() =>
                  controls.mutate({
                    [key]: !enabled,
                    reason: `${enabled ? "Pause" : "Resume"} ${label.toLowerCase()} from trial controls`,
                  })
                }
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
          <div key={k} className="rounded-lg border p-4">
            <p className="text-sm text-muted-foreground">{k}</p>
            <strong className="text-2xl">{v}</strong>
          </div>
        ))}
      </section>
      {controls.error && <p role="alert">{controls.error.message}</p>}
      {current && (
        <Manage
          key={current.id}
          row={current}
          onDone={() => void query.refetch()}
          onClose={() => setSelected("")}
        />
      )}
      <div className="mb-3 flex items-center gap-3">
        <Input
          className="max-w-xs"
          placeholder="Search by name or email"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <span className="text-sm text-muted-foreground">
          {shown.length} of {data.trials.length} trial users
        </span>
      </div>
      <div className="overflow-x-auto rounded-xl border">
        <table className="w-full text-left text-sm">
          <thead className="bg-muted/40">
            <tr>
              {[
                "User",
                "Joined",
                "Credit used",
                "Days left",
                "Calls",
                "Last sign-in",
                "Status",
                "",
              ].map((k) => (
                <th key={k} className="p-2 font-medium">
                  {k}
                </th>
              ))}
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
              return (
                <tr
                  key={t.id}
                  className={`border-t ${t.id === selected ? "bg-muted/40" : ""}`}
                >
                  <td className="p-2">
                    <div className="font-medium">{t.name || t.user}</div>
                    <div className="text-xs text-muted-foreground">
                      {t.user}{" "}
                      {t.google && <Badge variant="outline">Google</Badge>}
                    </div>
                  </td>
                  <td>{new Date(t.created_at).toLocaleDateString()}</td>
                  <td className="min-w-36 pr-3">
                    {minutes(t.seconds_used)} / {minutes(t.seconds_limit)} min
                    <div className="mt-1 h-1.5 rounded bg-muted">
                      <div
                        className={`h-1.5 rounded ${used >= 0.9 ? "bg-destructive" : "bg-primary"}`}
                        style={{ width: `${used * 100}%` }}
                      />
                    </div>
                  </td>
                  <td>
                    {!now || days === null ? "—" : days > 0 ? days : "Ended"}
                  </td>
                  <td>{t.calls}</td>
                  <td>
                    {t.last_login
                      ? new Date(t.last_login).toLocaleString()
                      : "—"}
                  </td>
                  <td>
                    {t.status === "ACTIVE" ? (
                      <Badge variant="secondary">Active</Badge>
                    ) : (
                      <Badge variant="destructive">Blocked</Badge>
                    )}
                  </td>
                  <td className="p-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setSelected(t.id)}
                    >
                      Manage
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!shown.length && (
          <p className="p-3">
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
    <section className="mb-6 space-y-4 rounded-xl border-2 border-primary/40 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{who}</h2>
          <p className="text-sm text-muted-foreground">
            {row.user} · {row.workspace} · {minutes(left)} of{" "}
            {minutes(row.seconds_limit)} minutes left
          </p>
        </div>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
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
          <Button disabled={act.isPending || (!add && !days)}>Apply</Button>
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
    </section>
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
