"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Loader2, RotateCw, Send, Trash2, Webhook } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { StatusPill } from "@/components/calls/call-status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { CodeBlock, CopyButton } from "@/components/ui/copy-button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { fullDate, timeAgo } from "@/lib/format";

type Delivery = Schemas["DeliveryOut"];

function DeliveryPill({ d }: { d: Delivery }) {
  if (d.status === "DELIVERED") return <StatusPill tone="success">Delivered</StatusPill>;
  if (d.status === "FAILED") return <StatusPill tone="danger">Failed</StatusPill>;
  return (
    <StatusPill tone="warning" live={d.attempts > 0}>
      {d.attempts > 0 ? `Retrying (${d.attempts})` : "Queued"}
    </StatusPill>
  );
}

export function WebhooksPanel({ orgId }: { orgId: string }) {
  const confirm = useConfirm();
  const qc = useQueryClient();
  const path = { org_id: orgId };
  const [secret, setSecret] = useState<string | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);

  const { data: hooks } = useQuery({
    queryKey: ["webhooks", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/webhooks", { params: { path } })),
  });
  const { data: deliveries } = useQuery({
    queryKey: ["deliveries", orgId],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/webhooks/deliveries", { params: { path, query: { limit: 20 } } })),
    refetchInterval: (q) => (q.state.data?.some((d) => d.status === "PENDING") ? 5000 : 30_000),
  });
  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["delivery", orgId, viewing],
    enabled: !!viewing,
    queryFn: async () =>
      unwrap(
        await api.GET("/v1/orgs/{org_id}/webhooks/deliveries/{delivery_id}", {
          params: { path: { ...path, delivery_id: viewing! } },
        }),
      ),
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["webhooks", orgId] });
    qc.invalidateQueries({ queryKey: ["deliveries", orgId] });
  };

  const add = useMutation({
    mutationFn: async (url: string) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/webhooks", {
          params: { path },
          body: { url, description: "", events: ["call.completed"] },
        }),
      ),
    onSuccess: () => {
      toast.success("Endpoint added. Send a test to check it.");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/webhooks/{webhook_id}", { params: { path: { ...path, webhook_id: id } } })),
    onSuccess: () => {
      toast.success("Endpoint deleted");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const ping = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/webhooks/{webhook_id}/test", { params: { path: { ...path, webhook_id: id } } })),
    onSuccess: () => {
      toast.success("Test event queued; see deliveries below");
      setTimeout(refresh, 3000);
    },
    onError: (e) => toast.error(e.message),
  });
  const reveal = useMutation({
    mutationFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/webhooks/signing-secret", { params: { path } })),
    onSuccess: (r) => setSecret(r.secret),
    onError: (e) => toast.error(e.message),
  });
  const rotate = useMutation({
    mutationFn: async () => unwrap(await api.POST("/v1/orgs/{org_id}/webhooks/signing-secret/rotate", { params: { path } })),
    onSuccess: (r) => {
      setSecret(r.secret);
      toast.success("New signing secret: update your receivers");
    },
    onError: (e) => toast.error(e.message),
  });

  function onAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    add.mutate(String(new FormData(form).get("url")), { onSuccess: () => form.reset() });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-heading text-base">
          <Webhook className="size-4 text-primary" /> Webhooks
        </CardTitle>
        <CardDescription>
          When a call ends and its results are ready, we POST a <code>call.completed</code> event to each URL, signed with your
          signing secret. Failed deliveries are retried for about 7 hours.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="space-y-1.5">
          <Label>Signing secret</Label>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-64 flex-1 rounded-lg border bg-muted/50 px-3 py-2 font-mono text-xs break-all">
              {secret ?? "whsec_••••••••••••••••"}
            </code>
            {secret ? (
              <CopyButton text={secret} label="Copy secret" />
            ) : (
              <Button size="sm" variant="outline" onClick={() => reveal.mutate()} disabled={reveal.isPending}>
                <Eye /> Reveal
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              disabled={rotate.isPending}
              onClick={async () =>
                (await confirm({
                  title: "Rotate the signing secret?",
                  description: "Signatures made with the old secret stop matching right away. Update your server with the new one.",
                  action: "Rotate secret",
                })) && rotate.mutate()
              }
            >
              <RotateCw /> Rotate
            </Button>
          </div>
        </div>

        <div className="space-y-3">
          <Label htmlFor="webhook-url">Endpoints</Label>
          {hooks && hooks.length > 0 && (
            <ul className="divide-y rounded-lg border">
              {hooks.map((h) => (
                <li key={h.id} className="flex flex-wrap items-center gap-2 px-3 py-2">
                  <span className="size-2 shrink-0 rounded-full bg-success" aria-hidden="true" />
                  <span className="min-w-0 flex-1 font-mono text-xs break-all">{h.url}</span>
                  <Button size="sm" variant="outline" onClick={() => ping.mutate(h.id)} disabled={ping.isPending}>
                    <Send /> Send test
                  </Button>
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={`Delete ${h.url}`}
                    className="text-muted-foreground hover:text-destructive"
                    onClick={async () =>
                      (await confirm({
                        title: "Delete this endpoint?",
                        description: "We stop sending events to it. Deliveries already made stay in the log.",
                        action: "Delete endpoint",
                      })) && remove.mutate(h.id)
                    }
                  >
                    <Trash2 />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={onAdd} className="flex flex-wrap gap-2">
            <Input
              id="webhook-url"
              name="url"
              type="url"
              required
              placeholder="https://crm.example.com/voice-webhook"
              className="h-9 min-w-64 flex-1 font-mono text-xs"
            />
            <Button type="submit" disabled={add.isPending}>
              {add.isPending && <Loader2 className="animate-spin" />} Add endpoint
            </Button>
          </form>
        </div>

        <div className="space-y-2">
          <Label>Recent deliveries</Label>
          <div className="overflow-hidden rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead className="pl-3">When</TableHead>
                  <TableHead>Event</TableHead>
                  <TableHead className="hidden md:table-cell">URL</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead className="pr-3" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {deliveries?.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="py-6 text-center text-sm text-muted-foreground">
                      Nothing sent yet.
                    </TableCell>
                  </TableRow>
                )}
                {deliveries?.map((d) => (
                  <TableRow key={d.id}>
                    <TableCell className="pl-3 whitespace-nowrap text-muted-foreground" title={fullDate(d.created_at)}>
                      {timeAgo(d.created_at)}
                    </TableCell>
                    <TableCell className="font-mono text-xs">{d.event}</TableCell>
                    <TableCell className="hidden max-w-56 truncate font-mono text-xs md:table-cell" title={d.url}>
                      {d.url}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-2">
                        <DeliveryPill d={d} />
                        {d.last_status_code && <span className="text-xs text-muted-foreground">HTTP {d.last_status_code}</span>}
                      </div>
                      {d.last_error && d.status !== "DELIVERED" && (
                        <div className="mt-1 max-w-64 truncate text-xs text-muted-foreground" title={d.last_error}>
                          {d.last_error}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="pr-3 text-right">
                      <Button size="sm" variant="ghost" onClick={() => setViewing(d.id)}>
                        View
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      </CardContent>

      <Dialog open={!!viewing} onOpenChange={(open) => !open && setViewing(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="font-heading text-lg">Delivery</DialogTitle>
            <DialogDescription>
              {detail ? (
                <>
                  {detail.event} to <span className="font-mono">{detail.url}</span> · {detail.attempts} attempt
                  {detail.attempts === 1 ? "" : "s"}
                  {detail.next_attempt_at && detail.status === "PENDING" && <> · next try {timeAgo(detail.next_attempt_at)}</>}
                </>
              ) : (
                "Loading…"
              )}
            </DialogDescription>
          </DialogHeader>
          {detailLoading && <Loader2 className="mx-auto size-5 animate-spin text-muted-foreground" />}
          {detail && (
            <div className="max-h-[60vh] overflow-y-auto">
              <CodeBlock code={JSON.stringify(detail.payload, null, 2)} label="Payload" />
            </div>
          )}
        </DialogContent>
      </Dialog>
    </Card>
  );
}
