"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Loader2, Plus, ShieldAlert } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { WebhooksPanel } from "@/components/developers/webhooks-panel";
import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { CodeBlock, CopyButton } from "@/components/ui/copy-button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { fullDate } from "@/lib/format";
import { useMyRole, useOrgId } from "@/lib/hooks";
import { TimeAgo } from "@/components/ui/time-ago";
import { cn } from "@/lib/utils";
import { useApiKeys } from "@/lib/queries/developers";
import { qk } from "@/lib/queries/keys";

type Lang = "curl" | "python" | "node";

function samples(): Record<Lang, string> {
  const api = "<API_URL>";
  return {
    curl: `curl -X POST ${api}/v1/calls \\
  -H "X-API-Key: <your key>" \\
  -H "Idempotency-Key: lead-1042" \\
  -H "Content-Type: application/json" \\
  -d '{
    "agent_id": "<agent id from the agent page URL>",
    "to_number": "+919876543210",
    "variables": {"name": "Rohit", "amount": "5,000"},
    "metadata": {"lead_id": 1042}
  }'

# Then read the result
curl -H "X-API-Key: <your key>" ${api}/v1/calls/<call id>`,
    python: `import httpx

r = httpx.post(
    "${api}/v1/calls",
    headers={"X-API-Key": "<your key>", "Idempotency-Key": "lead-1042"},
    json={
        "agent_id": "<agent id from the agent page URL>",
        "to_number": "+919876543210",
        "variables": {"name": "Rohit", "amount": "5,000"},
        "metadata": {"lead_id": 1042},
    },
)
r.raise_for_status()
call = r.json()
print(call["id"], call["status"])`,
    node: `const r = await fetch("${api}/v1/calls", {
  method: "POST",
  headers: {
    "X-API-Key": "<your key>",
    "Idempotency-Key": "lead-1042",
    "Content-Type": "application/json",
  },
  body: JSON.stringify({
    agent_id: "<agent id from the agent page URL>",
    to_number: "+919876543210",
    variables: { name: "Rohit", amount: "5,000" },
    metadata: { lead_id: 1042 },
  }),
});
if (!r.ok) throw new Error(await r.text());
const call = await r.json();
console.log(call.id, call.status);`,
  };
}

export default function DevelopersPage() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const qc = useQueryClient();
  const confirm = useConfirm();
  const allowed = role === "OWNER" || role === "ADMIN" || role === "DEVELOPER";
  const path = { org_id: orgId };
  const [creating, setCreating] = useState(false);
  const [newKey, setNewKey] = useState<string | null>(null);
  const [lang, setLang] = useState<Lang>("curl");

  const { data: keys, isLoading, isError, refetch } = useApiKeys(orgId, { enabled: allowed });
  const refresh = () => qc.invalidateQueries({ queryKey: qk.developers.apiKeys(orgId) });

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
    create.mutate(String(new FormData(event.currentTarget).get("name")));
  }

  function closeCreate(open: boolean) {
    setCreating(open);
    if (!open) setNewKey(null);
  }

  if (role && !allowed) {
    return (
      <>
        <PageHeader title="Developers" />
        <Alert>
          <ShieldAlert />
          <AlertTitle>Not available for your role</AlertTitle>
          <AlertDescription>Only owners, admins and developers can manage API keys and webhooks.</AlertDescription>
        </Alert>
      </>
    );
  }

  const active = keys?.filter((k) => !k.revoked_at) ?? [];
  const revoked = keys?.filter((k) => k.revoked_at) ?? [];

  return (
    <>
      <PageHeader
        title="Developers"
        description="API keys let your own systems start calls and read results; webhooks push the results to you."
        action={
          <Button size="lg" onClick={() => setCreating(true)}>
            <Plus /> Create API key
          </Button>
        }
      />

      <Dialog open={creating} onOpenChange={closeCreate}>
        <DialogContent className="sm:max-w-lg">
          {newKey ? (
            <div className="grid gap-4">
              <DialogHeader>
                <DialogTitle className="font-heading text-lg">Copy your new key</DialogTitle>
                <DialogDescription>This is the only time it is shown. Store it in your system&apos;s secrets.</DialogDescription>
              </DialogHeader>
              <div className="flex items-center gap-2 rounded-lg border bg-muted/50 p-2">
                <code className="min-w-0 flex-1 font-mono text-xs break-all">{newKey}</code>
                <CopyButton text={newKey} label="Copy key" showLabel />
              </div>
              <DialogFooter>
                <Button onClick={() => closeCreate(false)}>I have copied it</Button>
              </DialogFooter>
            </div>
          ) : (
            <form onSubmit={onCreate} className="grid gap-4">
              <DialogHeader>
                <DialogTitle className="font-heading text-lg">Create an API key</DialogTitle>
                <DialogDescription>Name it after the system that will use it, like &quot;CRM&quot; or &quot;Website&quot;.</DialogDescription>
              </DialogHeader>
              <div className="space-y-1.5">
                <Label htmlFor="key-name">Name</Label>
                <Input id="key-name" name="name" required maxLength={120} autoFocus />
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => closeCreate(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={create.isPending}>
                  {create.isPending && <Loader2 className="animate-spin" />} Create key
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>

      <div className="space-y-6">
        <Card className="overflow-hidden p-0">
          <CardHeader className="border-b px-5 py-4">
            <CardTitle className="flex items-center gap-2 font-heading text-base">
              <KeyRound className="size-4 text-primary" /> API keys
            </CardTitle>
          </CardHeader>
          <ul className="divide-y">
            {!keys && isError && <LoadError title="API keys couldn’t load." retry={() => void refetch()} />}
            {isLoading && (
              <li className="p-5">
                <Skeleton className="h-10" />
              </li>
            )}
            {keys?.length === 0 && (
              <li className="px-5 py-8 text-center text-sm text-muted-foreground">No keys yet. Create one to call the API.</li>
            )}
            {[...active, ...revoked].map((k) => (
              <li key={k.id} className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3", k.revoked_at && "opacity-60")}>
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {k.name}
                    {k.revoked_at && <span className="ml-2 text-xs font-normal text-muted-foreground">revoked</span>}
                  </p>
                  <p className="font-mono text-xs text-muted-foreground">vap_{k.lookup}_••••••••</p>
                </div>
                <div className="text-right text-xs text-muted-foreground">
                  <p title={k.last_used_at ? fullDate(k.last_used_at) : undefined}>
                    {k.last_used_at ? <>Used <TimeAgo date={k.last_used_at} /></> : "Never used"}
                  </p>
                  <p>Created <TimeAgo date={k.created_at} /></p>
                </div>
                {!k.revoked_at && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={revoke.isPending}
                    onClick={async () =>
                      (await confirm({
                        title: `Revoke "${k.name}"?`,
                        description: "Requests with this key are refused right away. This cannot be undone; create a new key if needed.",
                        action: "Revoke key",
                      })) && revoke.mutate(k.id)
                    }
                  >
                    Revoke
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="font-heading text-base">Place a call from your system</CardTitle>
            <CardDescription>
              <code>{"{placeholders}"}</code> in the agent&apos;s prompt and first message are filled from <code>variables</code>.
              Replace <code>&lt;API_URL&gt;</code> with your API address. Send an <code>Idempotency-Key</code> so a retried request never dials twice. Full guide:{" "}
              <code>backend/docs/api.md</code>.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Segmented
              label="Language"
              value={lang}
              onChange={setLang}
              options={[
                { value: "curl", label: "curl" },
                { value: "python", label: "Python" },
                { value: "node", label: "Node.js" },
              ]}
            />
            <CodeBlock code={samples()[lang]} label={`${lang} example`} />
          </CardContent>
        </Card>

        <WebhooksPanel orgId={orgId} />
      </div>
    </>
  );
}
