"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Lock, LogOut, Plus, Search, ShieldCheck, ShieldOff, UserCheck, UserX, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Field, Pager, TempPasswordDialog, useReasonPrompt } from "@/components/admin/admin-ui";
import { actionLabel } from "@/components/admin/audit-table";
import { ROLE_LABEL } from "@/components/admin/labels";
import { StatusPill } from "@/components/calls/call-status";
import { EmptyState, PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, ROLES, unwrap, type Role, type Schemas } from "@/lib/api/client";
import { fullDate } from "@/lib/format";
import { TimeAgo } from "@/components/ui/time-ago";
import { useMe } from "@/lib/hooks";
import { useAdminOrgs, useAdminUser, useAdminUsers } from "@/lib/queries/admin";
import { qk } from "@/lib/queries/keys";

type Filter = "" | "admins" | "locked" | "disabled" | "must_change";
type UserRow = Schemas["AdminUserRow"];
const LIMIT = 50;

const FAILURE: Record<string, string> = {
  wrong_password: "Wrong password",
  unknown_email: "No such account",
  locked: "Account locked",
  disabled: "Account disabled",
};

function UserState({ u }: { u: UserRow }) {
  if (!u.is_active) return <StatusPill tone="danger">Disabled</StatusPill>;
  if (u.locked) return <StatusPill tone="warning">Locked</StatusPill>;
  if (u.must_change_password) return <StatusPill tone="neutral">Password pending</StatusPill>;
  return <StatusPill tone="success">Active</StatusPill>;
}

/** Every user on the platform, and the account controls a platform admin needs. */
export default function UsersPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const selected = params.get("user");
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("");
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const [temp, setTemp] = useState<{ email: string; password: string } | null>(null);

  const { data, isLoading } = useAdminUsers({ limit: LIMIT, offset, q, filter: filter || undefined });
  const open = (id: string | null) => router.replace(id ? `${pathname}?user=${id}` : pathname, { scroll: false });

  return (
    <>
      <PageHeader
        title="Users"
        description="Everyone with an account, across all organizations. Reset passwords, sign people out, unlock or disable accounts."
        action={
          <Button onClick={() => setCreating(true)}>
            <Plus /> New user
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Search users"
            placeholder="Search email or name"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            className="pl-8"
          />
        </div>
        <Segmented
          label="Show"
          value={filter}
          onChange={(v) => {
            setFilter(v);
            setOffset(0);
          }}
          options={[
            { value: "", label: "All" },
            { value: "admins", label: "Platform admins" },
            { value: "locked", label: "Locked" },
            { value: "disabled", label: "Disabled" },
            { value: "must_change", label: "Password pending" },
          ]}
        />
      </div>

      <Card className="overflow-hidden p-0">
        {isLoading || !data ? (
          <Skeleton className="m-4 h-48" />
        ) : data.items.length === 0 ? (
          <div className="p-6">
            <EmptyState icon={Users} title="No users match" description="Clear the search or pick another filter." />
          </div>
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead className="pl-4">Person</TableHead>
                  <TableHead>Organizations</TableHead>
                  <TableHead>Account</TableHead>
                  <TableHead className="pr-4">Last sign-in</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((u) => (
                  <TableRow key={u.id} className="cursor-pointer" onClick={() => open(u.id)}>
                    <TableCell className="pl-4">
                      <button type="button" className="text-left font-medium hover:text-primary" onClick={() => open(u.id)}>
                        {u.full_name || u.email}
                      </button>
                      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                        {u.full_name && <span>{u.email}</span>} <span>{u.sign_in_method}</span>
                        {u.is_platform_admin && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-primary/10 px-1.5 py-0.5 font-medium text-primary">
                            <ShieldCheck className="size-3" /> Platform admin
                          </span>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="max-w-72">
                      {u.orgs.length === 0 ? (
                        <span className="text-muted-foreground">—</span>
                      ) : (
                        <span className="line-clamp-2 text-sm">
                          {u.orgs.map((o) => `${o.name} (${ROLE_LABEL[o.role] ?? o.role})`).join(", ")}
                        </span>
                      )}
                    </TableCell>
                    <TableCell>
                      <UserState u={u} />
                    </TableCell>
                    <TableCell className="pr-4 whitespace-nowrap text-muted-foreground">{u.last_login_at ? <TimeAgo date={u.last_login_at} /> : "Never"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Pager offset={offset} limit={LIMIT} total={data.total} onChange={setOffset} />
          </>
        )}
      </Card>

      <UserDialog userId={selected} onClose={() => open(null)} onTempPassword={setTemp} />
      <NewUserDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(email, password, id) => {
          setCreating(false);
          setTemp({ email, password });
          open(id);
        }}
      />
      <TempPasswordDialog email={temp?.email ?? ""} password={temp?.password ?? null} onClose={() => setTemp(null)} />
    </>
  );
}

function UserDialog({
  userId,
  onClose,
  onTempPassword,
}: {
  userId: string | null;
  onClose: () => void;
  onTempPassword: (t: { email: string; password: string }) => void;
}) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const [dialog, ask] = useReasonPrompt();
  const { data: u, isLoading } = useAdminUser(userId);
  const refresh = () => qc.invalidateQueries({ queryKey: qk.admin.all });

  type Action = "disable" | "enable" | "unlock" | "sign-out" | "reset-password";
  const act = useMutation({
    mutationFn: async ({ action, reason }: { action: Action; reason: string }) => {
      const params = { path: { user_id: userId! } };
      const body = { reason };
      switch (action) {
        case "disable":
          return unwrap(await api.POST("/v1/admin/users/{user_id}/disable", { params, body }));
        case "enable":
          return unwrap(await api.POST("/v1/admin/users/{user_id}/enable", { params, body }));
        case "unlock":
          return unwrap(await api.POST("/v1/admin/users/{user_id}/unlock", { params, body }));
        case "sign-out":
          return unwrap(await api.POST("/v1/admin/users/{user_id}/sign-out", { params, body }));
        case "reset-password":
          return unwrap(await api.POST("/v1/admin/users/{user_id}/reset-password", { params, body }));
      }
    },
    onSuccess: (result) => {
      if (result && "temp_password" in result) onTempPassword({ email: result.user.email, password: result.temp_password });
      else toast.success("Done");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const setAdmin = useMutation({
    mutationFn: async ({ value, reason }: { value: boolean; reason: string }) =>
      unwrap(
        await api.PUT("/v1/admin/users/{user_id}/platform-admin", {
          params: { path: { user_id: userId! } },
          body: { is_platform_admin: value, reason },
        }),
      ),
    onSuccess: (r) => {
      toast.success(r.is_platform_admin ? "Platform admin access granted" : "Platform admin access removed");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  const self = !!u && u.id === me?.id;
  const who = u?.full_name || u?.email || "this user";

  async function run(action: Action, title: string, description: string, label: string, destructive = false) {
    const reason = await ask({ title, description, action: label, destructive });
    if (reason) act.mutate({ action, reason });
  }

  async function toggleAdmin() {
    if (!u) return;
    const value = !u.is_platform_admin;
    const reason = await ask({
      title: value ? `Make ${who} a platform admin?` : `Remove platform admin from ${who}?`,
      description: value
        ? "They will see and control every organization, user and call on the platform."
        : "They lose the platform console at once and are signed out everywhere.",
      action: value ? "Grant access" : "Remove access",
      destructive: !value,
    });
    if (reason) setAdmin.mutate({ value, reason });
  }

  return (
    <>
    {dialog}
    <Dialog open={!!userId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        {isLoading || !u ? (
          <>
            <DialogTitle className="sr-only">User</DialogTitle>
            <Skeleton className="h-64" />
          </>
        ) : (
          <div className="space-y-5">
            <DialogHeader>
              <DialogTitle className="flex flex-wrap items-center gap-2 font-heading text-xl">
                {u.full_name || u.email} <UserState u={u} />
              </DialogTitle>
              <DialogDescription>
                {u.email}
                {u.is_platform_admin && " · Platform admin"}
                {self && " · This is you"}
              </DialogDescription>
            </DialogHeader>

            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Field label="Account created"><TimeAgo date={u.created_at} /></Field>
              <Field label="Last sign-in">{u.last_login_at ? <TimeAgo date={u.last_login_at} /> : "Never"}</Field>
              <Field label="Failed sign-ins in a row">{u.failed_logins}</Field>
              <Field label="Locked until">{u.locked_until && u.locked ? fullDate(u.locked_until) : "—"}</Field>
            </dl>

            <div>
              <p className="mb-2 text-xs font-medium text-muted-foreground">Organizations</p>
              {u.orgs.length === 0 ? (
                <p className="text-sm text-muted-foreground">Not a member of any organization.</p>
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {u.orgs.map((o) => (
                    <li key={o.id}>
                      <Link href={`/admin/orgs/${o.id}`} className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-sm hover:border-primary/40" onClick={onClose}>
                        {o.name} <span className="text-xs text-muted-foreground">{ROLE_LABEL[o.role] ?? o.role}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="flex flex-wrap gap-2 border-y py-4">
              <Button
                variant="outline"
                size="sm"
                disabled={self || act.isPending}
                onClick={() =>
                  run("reset-password", `Reset the password of ${who}?`, "A one-time password is shown to you once. Their sessions end now and they must choose a new password at sign-in.", "Reset password")
                }
              >
                <KeyRound /> Reset password
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={act.isPending}
                onClick={() => run("sign-out", `Sign ${who} out everywhere?`, "Every browser and device they are signed in on is signed out at once.", "Sign out everywhere")}
              >
                <LogOut /> Sign out everywhere
              </Button>
              {u.locked && (
                <Button variant="outline" size="sm" disabled={act.isPending} onClick={() => run("unlock", `Unlock ${who}?`, "They can try to sign in again right away.", "Unlock")}>
                  <Lock /> Unlock
                </Button>
              )}
              <Button variant="outline" size="sm" disabled={self || setAdmin.isPending} onClick={toggleAdmin}>
                {u.is_platform_admin ? <ShieldOff /> : <ShieldCheck />}
                {u.is_platform_admin ? "Remove platform admin" : "Make platform admin"}
              </Button>
              {u.is_active ? (
                <Button
                  variant="destructive"
                  size="sm"
                  disabled={self || act.isPending}
                  onClick={() => run("disable", `Disable ${who}?`, "They are signed out everywhere and cannot sign in until enabled again. Their data stays.", "Disable account", true)}
                >
                  <UserX /> Disable
                </Button>
              ) : (
                <Button variant="outline" size="sm" disabled={act.isPending} onClick={() => run("enable", `Enable ${who}?`, "They can sign in again.", "Enable account")}>
                  <UserCheck /> Enable
                </Button>
              )}
            </div>

            <div>
              <p className="mb-2 text-sm font-medium">Recent sign-ins</p>
              {u.sign_ins.length === 0 ? (
                <p className="text-sm text-muted-foreground">No sign-in attempts recorded.</p>
              ) : (
                <ul className="divide-y rounded-lg border text-sm">
                  {u.sign_ins.slice(0, 8).map((e) => (
                    <li key={e.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <span className={e.ok ? "" : "font-medium text-destructive"}>{e.ok ? "Signed in" : FAILURE[e.failure] ?? e.failure}</span>
                      <span className="font-mono text-xs text-muted-foreground">{e.ip ?? ""}</span>
                      <span className="text-muted-foreground" title={fullDate(e.created_at)}>
                        <TimeAgo date={e.created_at} />
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {u.actions.length > 0 && (
              <div>
                <p className="mb-2 text-sm font-medium">What they changed recently</p>
                <ul className="divide-y rounded-lg border text-sm">
                  {u.actions.slice(0, 8).map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <span className="min-w-0 truncate">
                        {actionLabel(a.action)}
                        {a.target && <span className="text-muted-foreground"> · {a.target}</span>}
                      </span>
                      <span className="shrink-0 text-muted-foreground"><TimeAgo date={a.created_at} /></span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
    </>
  );
}

function NewUserDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (email: string, password: string, id: string) => void;
}) {
  const qc = useQueryClient();
  const [kind, setKind] = useState<"member" | "admin">("member");
  const { data: orgs } = useAdminOrgs({}, { enabled: open });
  const create = useMutation({
    mutationFn: async (body: Schemas["AdminUserCreate"]) => unwrap(await api.POST("/v1/admin/users", { body })),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: qk.admin.all });
      onCreated(r.user.email, r.temp_password, r.user.id);
    },
    onError: (e) => toast.error(e.message),
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    create.mutate({
      email: String(f.get("email")),
      full_name: String(f.get("full_name") ?? ""),
      is_platform_admin: kind === "admin",
      ...(kind === "member" ? { org_id: String(f.get("org_id")), role: String(f.get("role")) as Role } : {}),
    });
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={onSubmit} className="space-y-4">
          <DialogHeader>
            <DialogTitle className="font-heading text-lg">New user</DialogTitle>
            <DialogDescription>You get a one-time password to hand over. They choose their own at the first sign-in.</DialogDescription>
          </DialogHeader>
          <Segmented
            label="Kind of user"
            role="radiogroup"
            value={kind}
            onChange={setKind}
            options={[
              { value: "member", label: "Organization member" },
              { value: "admin", label: "Platform admin" },
            ]}
          />
          <div className="space-y-1">
            <Label htmlFor="new-email">Email</Label>
            <Input id="new-email" name="email" type="email" required autoFocus />
          </div>
          <div className="space-y-1">
            <Label htmlFor="new-name">Name</Label>
            <Input id="new-name" name="full_name" />
          </div>
          {kind === "member" ? (
            <div className="grid grid-cols-[minmax(0,1fr)_10rem] gap-3">
              <div className="space-y-1">
                <Label htmlFor="new-org">Organization</Label>
                <select id="new-org" name="org_id" required className={selectClass} defaultValue="">
                  <option value="" disabled>
                    Choose…
                  </option>
                  {orgs?.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="new-role">Role</Label>
                <select id="new-role" name="role" className={selectClass} defaultValue="VIEWER">
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {ROLE_LABEL[r]}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          ) : (
            <p className="rounded-lg border border-warning/30 bg-warning/[0.06] p-3 text-sm">
              Platform admins see and control every organization, user and call. Give this only to people who run the platform.
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending}>
              Create user
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
