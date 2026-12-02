"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { StatusPill } from "@/components/calls/call-status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { timeAgo } from "@/lib/format";
import { useMe } from "@/lib/hooks";

function slugify(name: string) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export default function AdminOrgsPage() {
  const { data: me } = useMe();
  const confirm = useConfirm();
  const qc = useQueryClient();
  const [slug, setSlug] = useState("");
  const [formKey, setFormKey] = useState(0);

  const { data: orgs } = useQuery({
    queryKey: ["orgs"],
    queryFn: async () => unwrap(await api.GET("/v1/orgs")),
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["orgs"] });
    qc.invalidateQueries({ queryKey: ["me"] });
  };

  const create = useMutation({
    mutationFn: async (body: Schemas["OrgCreate"]) => unwrap(await api.POST("/v1/orgs", { body })),
    onSuccess: (o) => {
      toast.success(`${o.name} created`);
      setSlug("");
      setFormKey((k) => k + 1);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const setStatus = useMutation({
    mutationFn: async ({ id, status }: { id: string; status: Schemas["OrgStatus"] }) =>
      unwrap(await api.PATCH("/v1/orgs/{org_id}", { params: { path: { org_id: id } }, body: { status } })),
    onSuccess: () => refresh(),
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

  if (me && !me.is_platform_admin) {
    return <p className="text-sm text-muted-foreground">Platform admins only.</p>;
  }

  return (
    <>
      <PageHeader title="Organizations" description="Every customer on the platform. Create one and name its owner." />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="font-heading text-base">New organization</CardTitle>
          <CardDescription>If the owner has no account yet, give an initial password (8+ characters).</CardDescription>
        </CardHeader>
        <CardContent>
          <form key={formKey} onSubmit={onCreate} className="grid gap-3 md:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="name">Name</Label>
              <Input id="name" name="name" required minLength={2} onChange={(e) => setSlug(slugify(e.target.value))} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="slug">Slug</Label>
              <Input id="slug" value={slug} onChange={(e) => setSlug(e.target.value)} required pattern="[a-z0-9]+(-[a-z0-9]+)*" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="concurrency_limit">Concurrent calls</Label>
              <Input id="concurrency_limit" name="concurrency_limit" type="number" min={1} max={500} defaultValue={2} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="owner_email">Owner email</Label>
              <Input id="owner_email" name="owner_email" type="email" required />
            </div>
            <div className="space-y-1">
              <Label htmlFor="owner_full_name">Owner name</Label>
              <Input id="owner_full_name" name="owner_full_name" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="owner_password">Owner initial password</Label>
              <Input id="owner_password" name="owner_password" type="password" minLength={8} />
            </div>
            <div className="md:col-span-3">
              <Button type="submit" disabled={create.isPending}>
                Create organization
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card className="overflow-hidden p-0">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-4">Name</TableHead>
              <TableHead>Slug</TableHead>
              <TableHead>Concurrent calls</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="w-28" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {orgs?.map((o) => (
              <TableRow key={o.id}>
                <TableCell className="pl-4">
                  <Link href={`/orgs/${o.id}`} className="font-medium hover:text-primary">
                    {o.name}
                  </Link>
                </TableCell>
                <TableCell className="font-mono text-xs">{o.slug}</TableCell>
                <TableCell>{o.concurrency_limit}</TableCell>
                <TableCell>
                  <StatusPill tone={o.status === "ACTIVE" ? "success" : "danger"}>{o.status === "ACTIVE" ? "Active" : "Suspended"}</StatusPill>
                </TableCell>
                <TableCell className="text-muted-foreground">{timeAgo(o.created_at)}</TableCell>
                <TableCell>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={setStatus.isPending}
                    onClick={async () => {
                      if (o.status !== "ACTIVE") return setStatus.mutate({ id: o.id, status: "ACTIVE" });
                      if (
                        await confirm({
                          title: `Suspend ${o.name}?`,
                          description: "Its members and API keys are refused, incoming calls are rejected and its campaigns stop dialling. Activate it again at any time.",
                          action: "Suspend",
                        })
                      )
                        setStatus.mutate({ id: o.id, status: "SUSPENDED" });
                    }}
                  >
                    {o.status === "ACTIVE" ? "Suspend" : "Activate"}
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
