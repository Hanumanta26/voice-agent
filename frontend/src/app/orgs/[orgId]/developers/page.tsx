"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { WebhooksPanel } from "@/components/developers/webhooks-panel";
import { PageHeader } from "@/components/shell/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";

export default function DevelopersPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const qc = useQueryClient();
  const allowed = role === "OWNER" || role === "ADMIN" || role === "DEVELOPER";
  const path = { org_id: orgId };
  const [newKey, setNewKey] = useState<string | null>(null);

  const { data: keys } = useQuery({
    queryKey: ["api-keys", orgId],
    enabled: allowed,
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/api-keys", { params: { path } })),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["api-keys", orgId] });

  const create = useMutation({
    mutationFn: async (name: string) => unwrap(await api.POST("/v1/orgs/{org_id}/api-keys", { params: { path }, body: { name } })),
    onSuccess: (k) => {
      setNewKey(k.key);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const revoke = useMutation({
    mutationFn: async (keyId: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/api-keys/{key_id}", { params: { path: { ...path, key_id: keyId } } })),
    onSuccess: () => {
      toast.success("Key revoked");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    create.mutate(String(new FormData(form).get("name")), { onSuccess: () => form.reset() });
  }

  if (role && !allowed) {
    return (
      <>
        <PageHeader title="Developers" />
        <p className="text-sm text-muted-foreground">Only owners, admins and developers can manage API keys.</p>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Developers"
        description="API keys let your own systems start calls and read results; webhooks push the results to you."
      />

      {newKey && (
        <Alert className="mb-6">
          <AlertTitle>Copy this key now — it will not be shown again</AlertTitle>
          <AlertDescription>
            <div className="mt-2 flex items-center gap-2">
              <code className="break-all rounded bg-muted px-2 py-1 text-xs">{newKey}</code>
              <Button
                size="icon"
                variant="outline"
                aria-label="Copy key"
                onClick={() => navigator.clipboard.writeText(newKey).then(() => toast.success("Copied"))}
              >
                <Copy className="size-4" />
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      )}

      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="text-base">Create a key</CardTitle>
          <CardDescription>Name it after the system that will use it, like &quot;CRM&quot; or &quot;Website&quot;.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={onCreate} className="flex flex-wrap items-end gap-3">
            <div className="min-w-64 flex-1 space-y-1">
              <Label htmlFor="name">Name</Label>
              <Input id="name" name="name" required maxLength={120} />
            </div>
            <Button type="submit" disabled={create.isPending}>
              Create key
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Key</TableHead>
              <TableHead>Created</TableHead>
              <TableHead>Last used</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="w-24" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {keys?.length === 0 && (
              <TableRow>
                <TableCell colSpan={6} className="text-muted-foreground">
                  No keys yet.
                </TableCell>
              </TableRow>
            )}
            {keys?.map((k) => (
              <TableRow key={k.id}>
                <TableCell>{k.name}</TableCell>
                <TableCell className="font-mono text-xs">vap_{k.lookup}_…</TableCell>
                <TableCell>{new Date(k.created_at).toLocaleDateString()}</TableCell>
                <TableCell>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</TableCell>
                <TableCell>
                  {k.revoked_at ? <Badge variant="outline">Revoked</Badge> : <Badge variant="secondary">Active</Badge>}
                </TableCell>
                <TableCell>
                  {!k.revoked_at && (
                    <Button variant="outline" size="sm" onClick={() => revoke.mutate(k.id)}>
                      Revoke
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-base">Place a call from your system</CardTitle>
          <CardDescription>
            <code>{"{placeholders}"}</code> in the agent&apos;s prompt and first message are filled from <code>variables</code>.
            Send an <code>Idempotency-Key</code> so a retried request never dials twice. Full guide: <code>backend/docs/api.md</code>.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <pre className="overflow-x-auto rounded bg-muted p-3 text-xs">
            {`curl -X POST <API_URL>/v1/calls \\
  -H "X-API-Key: <your key>" \\
  -H "Idempotency-Key: lead-1042" \\
  -H "Content-Type: application/json" \\
  -d '{
    "agent_id": "<agent id from the agent's page URL>",
    "to_number": "+919876543210",
    "variables": {"name": "Rohit", "amount": "5,000"},
    "metadata": {"lead_id": 1042}
  }'

curl -H "X-API-Key: <your key>" <API_URL>/v1/calls/<call id>`}
          </pre>
        </CardContent>
      </Card>

      <WebhooksPanel orgId={orgId} />
    </>
  );
}
