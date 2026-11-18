"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Eye, RotateCw, Send, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api/client";

function copy(text: string) {
  navigator.clipboard.writeText(text).then(() => toast.success("Copied"));
}

export function WebhooksPanel({ orgId }: { orgId: string }) {
  const qc = useQueryClient();
  const path = { org_id: orgId };
  const [secret, setSecret] = useState<string | null>(null);

  const { data: hooks } = useQuery({
    queryKey: ["webhooks", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/webhooks", { params: { path } })),
  });
  const { data: deliveries } = useQuery({
    queryKey: ["deliveries", orgId],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/webhooks/deliveries", { params: { path, query: { limit: 20 } } })),
    refetchInterval: 5000,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["webhooks", orgId] });
    qc.invalidateQueries({ queryKey: ["deliveries", orgId] });
  };

  const add = useMutation({
    mutationFn: async (url: string) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/webhooks", { params: { path }, body: { url, description: "", events: ["call.completed"] } })),
    onSuccess: () => {
      toast.success("Webhook added");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/webhooks/{webhook_id}", { params: { path: { ...path, webhook_id: id } } })),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(e.message),
  });
  const ping = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/webhooks/{webhook_id}/test", { params: { path: { ...path, webhook_id: id } } })),
    onSuccess: () => {
      toast.success("Test event queued; see deliveries below");
      setTimeout(refresh, 4000);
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
    <Card className="mt-6">
      <CardHeader>
        <CardTitle className="text-base">Webhooks</CardTitle>
        <CardDescription>
          When a call ends and its results are ready, we POST a <code>call.completed</code> event to each URL, signed with
          your signing secret. Failed deliveries are retried for about 7 hours.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="space-y-2">
          <Label>Signing secret</Label>
          <div className="flex flex-wrap items-center gap-2">
            <code className="min-w-64 flex-1 break-all rounded bg-muted px-2 py-1.5 text-xs">{secret ?? "whsec_••••••••••••"}</code>
            {secret ? (
              <Button size="icon" variant="outline" aria-label="Copy secret" onClick={() => copy(secret)}>
                <Copy className="size-4" />
              </Button>
            ) : (
              <Button size="sm" variant="outline" onClick={() => reveal.mutate()}>
                <Eye className="size-4" /> Reveal
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() => window.confirm("Rotate the secret? Signatures with the old one stop matching right away.") && rotate.mutate()}
            >
              <RotateCw className="size-4" /> Rotate
            </Button>
          </div>
        </div>

        <form onSubmit={onAdd} className="flex flex-wrap items-end gap-3">
          <div className="min-w-64 flex-1 space-y-1">
            <Label htmlFor="webhook-url">Endpoint URL</Label>
            <Input id="webhook-url" name="url" type="url" required placeholder="https://crm.example.com/voice-webhook" />
          </div>
          <Button type="submit" disabled={add.isPending}>
            Add endpoint
          </Button>
        </form>

        {hooks && hooks.length > 0 && (
          <Table>
            <TableBody>
              {hooks.map((h) => (
                <TableRow key={h.id}>
                  <TableCell className="break-all font-mono text-xs">{h.url}</TableCell>
                  <TableCell className="w-48 text-right">
                    <Button size="sm" variant="outline" onClick={() => ping.mutate(h.id)} disabled={ping.isPending}>
                      <Send className="size-4" /> Send test
                    </Button>
                    <Button size="icon" variant="ghost" aria-label="Delete endpoint" onClick={() => remove.mutate(h.id)}>
                      <Trash2 className="size-4" />
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}

        <div className="space-y-2">
          <Label>Recent deliveries</Label>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Event</TableHead>
                <TableHead>URL</TableHead>
                <TableHead>Result</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {deliveries?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-muted-foreground">
                    Nothing sent yet.
                  </TableCell>
                </TableRow>
              )}
              {deliveries?.map((d) => (
                <TableRow key={d.id}>
                  <TableCell>{new Date(d.created_at).toLocaleString()}</TableCell>
                  <TableCell className="font-mono text-xs">{d.event}</TableCell>
                  <TableCell className="max-w-64 truncate font-mono text-xs" title={d.url}>
                    {d.url}
                  </TableCell>
                  <TableCell>
                    <Badge variant={d.status === "DELIVERED" ? "secondary" : d.status === "FAILED" ? "destructive" : "outline"}>
                      {d.status === "PENDING" && d.attempts > 0 ? `retrying (${d.attempts})` : d.status.toLowerCase()}
                    </Badge>
                    {d.last_status_code && <span className="ml-2 text-xs text-muted-foreground">HTTP {d.last_status_code}</span>}
                    {d.last_error && d.status !== "DELIVERED" && (
                      <div className="mt-1 max-w-64 truncate text-xs text-muted-foreground" title={d.last_error}>
                        {d.last_error}
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
