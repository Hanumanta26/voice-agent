"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ROLES, api, unwrap, type Role } from "@/lib/api/client";
import { useMe, useMyRole, useOrgId } from "@/lib/hooks";

const selectClass = "h-9 rounded-md border bg-background px-2 text-sm";

export default function TeamPage() {
  const orgId = useOrgId()!;
  const myRole = useMyRole(orgId);
  const { data: me } = useMe();
  const qc = useQueryClient();
  const canManage = myRole === "OWNER" || myRole === "ADMIN";
  const assignable = myRole === "OWNER" ? ROLES : ROLES.filter((r) => r !== "OWNER");
  const path = { org_id: orgId };

  const { data: members, isLoading } = useQuery({
    queryKey: ["members", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/members", { params: { path } })),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["members", orgId] });

  const add = useMutation({
    mutationFn: async (body: { email: string; full_name: string; role: Role; password?: string }) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/members", { params: { path }, body })),
    onSuccess: (m) => {
      toast.success(`${m.email} added as ${m.role}`);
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
    onSuccess: () => refresh(),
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

  const [formKey, setFormKey] = useState(0);
  function onAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const password = String(f.get("password") ?? "");
    add.mutate(
      {
        email: String(f.get("email")),
        full_name: String(f.get("full_name") ?? ""),
        role: f.get("role") as Role,
        ...(password ? { password } : {}),
      },
      { onSuccess: () => setFormKey((k) => k + 1) },
    );
  }

  return (
    <>
      <PageHeader title="Team" description="People in this organization and what each one can do." />

      {canManage && (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle className="text-base">Add a member</CardTitle>
            <CardDescription>
              New people need an initial password (8+ characters). Existing users are just added. Email invites come
              later.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form key={formKey} onSubmit={onAdd} className="grid gap-3 md:grid-cols-[2fr_2fr_1.5fr_2fr_auto] md:items-end">
              <div className="space-y-1">
                <Label htmlFor="email">Email</Label>
                <Input id="email" name="email" type="email" required />
              </div>
              <div className="space-y-1">
                <Label htmlFor="full_name">Name</Label>
                <Input id="full_name" name="full_name" />
              </div>
              <div className="space-y-1">
                <Label htmlFor="role">Role</Label>
                <select id="role" name="role" defaultValue="VIEWER" className={`${selectClass} w-full`}>
                  {assignable.map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="password">Initial password</Label>
                <Input id="password" name="password" type="password" minLength={8} />
              </div>
              <Button type="submit" disabled={add.isPending}>
                Add
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Email</TableHead>
              <TableHead>Role</TableHead>
              <TableHead>Joined</TableHead>
              {canManage && <TableHead className="w-12" />}
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={5} className="text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            )}
            {members?.map((m) => {
              const editable = canManage && m.user_id !== me?.id && (myRole === "OWNER" || m.role !== "OWNER");
              return (
                <TableRow key={m.user_id}>
                  <TableCell>{m.full_name || "—"}</TableCell>
                  <TableCell>{m.email}</TableCell>
                  <TableCell>
                    {editable ? (
                      <select
                        aria-label={`Role for ${m.email}`}
                        className={selectClass}
                        value={m.role}
                        onChange={(e) => changeRole.mutate({ userId: m.user_id, role: e.target.value as Role })}
                      >
                        {assignable.map((r) => (
                          <option key={r}>{r}</option>
                        ))}
                      </select>
                    ) : (
                      m.role
                    )}
                  </TableCell>
                  <TableCell>{new Date(m.joined_at).toLocaleDateString()}</TableCell>
                  {canManage && (
                    <TableCell>
                      {editable && (
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Remove ${m.email}`}
                          onClick={() => remove.mutate(m.user_id)}
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      )}
                    </TableCell>
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
