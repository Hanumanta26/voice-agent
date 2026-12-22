"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Trash2, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ROLES, api, unwrap, type Role } from "@/lib/api/client";
import { useMe, useMyRole, useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useMembers } from "@/lib/queries/org";
import { qk } from "@/lib/queries/keys";

export const ROLE_INFO: Record<Role, { label: string; text: string; className: string }> = {
  OWNER: { label: "Owner", text: "Everything, including billing and removing admins.", className: "bg-primary/12 text-primary" },
  ADMIN: { label: "Admin", text: "Manages people, keys, numbers and settings.", className: "bg-chart-4/15 text-chart-4" },
  BUILDER: { label: "Builder", text: "Builds, edits and tests agents and knowledge.", className: "bg-success/12 text-success" },
  CAMPAIGN_MANAGER: { label: "Campaign manager", text: "Runs campaigns and the do-not-call list.", className: "bg-warning/15 text-warning" },
  DEVELOPER: { label: "Developer", text: "API keys and webhooks.", className: "bg-chart-4/10 text-chart-4" },
  VIEWER: { label: "Viewer", text: "Reads calls and results; changes nothing.", className: "bg-muted text-muted-foreground" },
};

export function initials(name: string, email: string): string {
  return (
    (name || email)
      .split(/[\s@.]+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase())
      .join("") || "?"
  );
}

export default function TeamPage() {
  const orgId = useOrgId()!;
  const myRole = useMyRole(orgId);
  const { data: me } = useMe();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const canManage = myRole === "OWNER" || myRole === "ADMIN";
  const assignable = myRole === "OWNER" ? ROLES : ROLES.filter((r) => r !== "OWNER");
  const path = { org_id: orgId };
  const [adding, setAdding] = useState(false);
  const [newRole, setNewRole] = useState<Role>("VIEWER");

  const { data: members, isLoading, isError, refetch } = useMembers(orgId);
  const refresh = () => qc.invalidateQueries({ queryKey: qk.org.members(orgId) });

  const add = useMutation({
    mutationFn: async (body: { email: string; full_name: string; role: Role; password?: string }) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/members", { params: { path }, body })),
    onSuccess: (m) => {
      toast.success(`${m.email} added as ${ROLE_INFO[m.role].label}`);
      setAdding(false);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const changeRole = useMutation({
    mutationFn: async ({ userId, role }: { userId: string; role: Role }) =>
      unwrap(
        await api.PATCH("/v1/orgs/{org_id}/members/{user_id}", {
          params: { path: { ...path, user_id: userId } },
          body: { role },
        }),
      ),
    onSuccess: (m) => {
      toast.success(`${m.email} is now ${ROLE_INFO[m.role].label}`);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async (userId: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/members/{user_id}", { params: { path: { ...path, user_id: userId } } })),
    onSuccess: () => {
      toast.success("Member removed");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  function onAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const password = String(f.get("password") ?? "");
    add.mutate({
      email: String(f.get("email")),
      full_name: String(f.get("full_name") ?? ""),
      role: newRole,
      ...(password ? { password } : {}),
    });
  }

  return (
    <>
      <PageHeader
        title="Team"
        description="People in this organization and what each one can do."
        action={
          canManage && (
            <Button size="lg" onClick={() => setAdding(true)}>
              <UserPlus /> Add member
            </Button>
          )
        }
      />

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={onAdd} className="grid gap-4">
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">Add a member</DialogTitle>
              <DialogDescription>
                New people need an initial password (8+ characters) that they can change later. People who already have an
                account are just added.
              </DialogDescription>
            </DialogHeader>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input id="email" name="email" type="email" required autoFocus />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="full_name">Name</Label>
                <Input id="full_name" name="full_name" />
              </div>
            </div>
            <fieldset className="space-y-1.5">
              <legend className="mb-1.5 text-sm font-medium">Role</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {assignable.map((r) => (
                  <label
                    key={r}
                    className={cn(
                      "flex cursor-pointer gap-2.5 rounded-lg border p-2.5 text-sm transition-colors hover:bg-muted/50 has-focus-visible:ring-2 has-focus-visible:ring-ring",
                      newRole === r && "border-primary bg-primary/[0.04]",
                    )}
                  >
                    <input
                      type="radio"
                      name="role"
                      value={r}
                      checked={newRole === r}
                      onChange={() => setNewRole(r)}
                      className="mt-0.5 accent-primary"
                    />
                    <span>
                      <span className="block font-medium">{ROLE_INFO[r].label}</span>
                      <span className="block text-xs text-muted-foreground">{ROLE_INFO[r].text}</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="space-y-1.5">
              <Label htmlFor="password">Initial password</Label>
              <Input id="password" name="password" type="password" minLength={8} autoComplete="new-password" />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setAdding(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={add.isPending}>
                {add.isPending && <Loader2 className="animate-spin" />} Add member
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {!members && isError && <LoadError title="Members couldn’t load." retry={() => void refetch()} />}
      <Card className="overflow-hidden p-0">
        <ul className="divide-y">
          {isLoading &&
            Array.from({ length: 3 }, (_, i) => (
              <li key={i} className="p-4">
                <Skeleton className="h-10" />
              </li>
            ))}
          {members?.map((m) => {
            const you = m.user_id === me?.id;
            const editable = canManage && !you && (myRole === "OWNER" || m.role !== "OWNER");
            return (
              <li key={m.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-muted font-heading text-sm font-bold">
                  {initials(m.full_name, m.email)}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">
                    {m.full_name || m.email}
                    {you && <span className="ml-2 text-xs font-normal text-muted-foreground">(you)</span>}
                  </p>
                  <p className="truncate text-sm text-muted-foreground">
                    {m.full_name ? `${m.email} · ` : ""}joined <TimeAgo date={m.joined_at} />
                  </p>
                </div>
                {editable ? (
                  <select
                    aria-label={`Role for ${m.email}`}
                    className={cn(selectClass, "w-auto")}
                    value={m.role}
                    disabled={changeRole.isPending}
                    onChange={(e) => changeRole.mutate({ userId: m.user_id, role: e.target.value as Role })}
                  >
                    {assignable.map((r) => (
                      <option key={r} value={r}>
                        {ROLE_INFO[r].label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Badge className={ROLE_INFO[m.role].className}>{ROLE_INFO[m.role].label}</Badge>
                )}
                {canManage && (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove ${m.email}`}
                    className={cn("text-muted-foreground hover:text-destructive", !editable && "invisible")}
                    onClick={async () =>
                      (await confirm({
                        title: `Remove ${m.full_name || m.email}?`,
                        description: "They lose access to this organization right away. Their account and past work stay.",
                        action: "Remove member",
                      })) && remove.mutate(m.user_id)
                    }
                  >
                    <Trash2 />
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      </Card>
    </>
  );
}
