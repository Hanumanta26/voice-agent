"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { type FormEvent } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useConfirm } from "@/components/ui/confirm";
import { api, unwrap } from "@/lib/api/client";
import { useMe } from "@/lib/hooks";

/** Platform admin: the pool of Jio DIDs and which organization each one belongs to. */
export default function AdminNumbersPage() {
  const confirm = useConfirm();
  const { data: me } = useMe();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-numbers"] });

  const { data: numbers } = useQuery({
    queryKey: ["admin-numbers"],
    enabled: !!me?.is_platform_admin,
    queryFn: async () => unwrap(await api.GET("/v1/admin/phone-numbers")),
  });
  const { data: orgs } = useQuery({ queryKey: ["orgs"], queryFn: async () => unwrap(await api.GET("/v1/orgs")) });

  const add = useMutation({
    mutationFn: async (body: { e164: string; label: string }) => unwrap(await api.POST("/v1/admin/phone-numbers", { body })),
    onSuccess: (n) => {
      toast.success(`${n.e164} added`);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const assign = useMutation({
    mutationFn: async ({ id, org_id }: { id: string; org_id: string | null }) =>
      unwrap(await api.PATCH("/v1/admin/phone-numbers/{number_id}", { params: { path: { number_id: id } }, body: { org_id } })),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE("/v1/admin/phone-numbers/{number_id}", { params: { path: { number_id: id } } })),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(e.message),
  });

  function onAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    add.mutate(
      { e164: String(f.get("e164")).replace(/[\s-]/g, ""), label: String(f.get("label") ?? "") },
      { onSuccess: () => form.reset() },
    );
  }

  if (me && !me.is_platform_admin) return <p className="text-sm text-muted-foreground">Platform admins only.</p>;

  return (
    <>
      <PageHeader
        title="Phone numbers"
        description="Jio DIDs on our trunk. Give a number to an organization; the organization picks the agent that answers it."
      />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="text-base">Add a number</CardTitle>
          <CardDescription>Our block is +91 22 3534 6102 to 6130. Check a number is not used by another service first.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={onAdd} className="flex flex-wrap items-end gap-3">
            <div className="space-y-1">
              <Label htmlFor="e164">Number</Label>
              <Input id="e164" name="e164" required placeholder="+912235346110" pattern="\+[1-9][0-9 \-]{6,18}" />
            </div>
            <div className="min-w-48 flex-1 space-y-1">
              <Label htmlFor="label">Label</Label>
              <Input id="label" name="label" maxLength={120} placeholder="Acme support line" />
            </div>
            <Button type="submit" disabled={add.isPending}>
              Add number
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card className="overflow-hidden p-0">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-4">Number</TableHead>
              <TableHead>Label</TableHead>
              <TableHead>Organization</TableHead>
              <TableHead className="w-12" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {numbers?.length === 0 && (
              <TableRow>
                <TableCell colSpan={4} className="py-8 text-center text-sm text-muted-foreground">
                  No numbers yet. Add the first one above.
                </TableCell>
              </TableRow>
            )}
            {numbers?.map((n) => (
              <TableRow key={n.id}>
                <TableCell className="pl-4 font-mono">{n.e164}</TableCell>
                <TableCell>{n.label || "—"}</TableCell>
                <TableCell>
                  <select
                    aria-label={`Organization for ${n.e164}`}
                    className={`${selectClass} w-auto`}
                    value={n.org_id ?? ""}
                    onChange={(e) => assign.mutate({ id: n.id, org_id: e.target.value || null })}
                  >
                    <option value="">Unassigned</option>
                    {orgs?.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </TableCell>
                <TableCell>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Delete ${n.e164}`}
                    onClick={async () =>
                      (await confirm({ title: `Delete ${n.e164}?`, description: "The number stops answering and is removed from its organization.", action: "Delete number" })) &&
                      remove.mutate(n.id)
                    }
                  >
                    <Trash2 className="size-4" />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </>
  );
}
