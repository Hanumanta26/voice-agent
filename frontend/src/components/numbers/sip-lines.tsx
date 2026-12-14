"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Cable, Plus, RefreshCw, Trash2, Wifi } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { useBilling, useSipTrunks } from "@/lib/queries/billing";
import { qk } from "@/lib/queries/keys";
import { cn } from "@/lib/utils";

type Trunk = Schemas["TrunkOut"];
type PhoneNumber = Schemas["PhoneNumberOut"];

const STATUS: Record<string, { label: string; tone: string }> = {
  ACTIVE: { label: "Connected", tone: "bg-success/12 text-success" },
  PENDING: { label: "Waiting to connect", tone: "bg-warning/12 text-warning" },
  FAILED: { label: "Not connected", tone: "bg-destructive/12 text-destructive" },
  DISABLED: { label: "Off", tone: "bg-muted text-muted-foreground" },
};

/** Which number outbound calls show, and so which line they use. */
export function CallerNumber({ orgId, numbers, canManage }: { orgId: string; numbers: PhoneNumber[]; canManage: boolean }) {
  const qc = useQueryClient();
  const { data: bill } = useBilling(orgId);
  const save = useMutation({
    mutationFn: async (numberId: string | null) =>
      unwrap(
        await api.PUT("/v1/orgs/{org_id}/default-number", {
          params: { path: { org_id: orgId } },
          body: { number_id: numberId },
        }),
      ),
    onSuccess: () => {
      toast.success("Calls will show this number");
      void qc.invalidateQueries({ queryKey: qk.billing.detail(orgId) });
    },
    onError: (e) => toast.error(e.message),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle className="font-heading text-base">Calls go out from</CardTitle>
        <CardDescription>
          The number the people you call see. One of yours on your own SIP line sends calls through that line, with no
          phone charges from us.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <select
          aria-label="Default caller number"
          className={cn(selectClass, "max-w-md")}
          disabled={!canManage || save.isPending || !bill}
          value={bill?.default_number_id ?? ""}
          onChange={(e) => save.mutate(e.target.value || null)}
        >
          <option value="">Our shared number (our phone line)</option>
          {numbers.map((n) => (
            <option key={n.id} value={n.id}>
              {n.e164} · {n.trunk_id ? "your SIP line" : "our phone line"}
            </option>
          ))}
        </select>
      </CardContent>
    </Card>
  );
}

/** Bring your own carrier: the org's SIP lines, their numbers, and whether our switch reaches them. */
export function SipLines({ orgId, numbers, canManage }: { orgId: string; numbers: PhoneNumber[]; canManage: boolean }) {
  const qc = useQueryClient();
  const { data: trunks } = useSipTrunks(orgId);
  const [adding, setAdding] = useState(false);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: qk.trunks.list(orgId) });
    void qc.invalidateQueries({ queryKey: qk.numbers.list(orgId) });
    void qc.invalidateQueries({ queryKey: qk.billing.detail(orgId) });
  };

  const create = useMutation({
    mutationFn: async (body: Schemas["TrunkCreate"]) =>
      unwrap(await api.POST("/v1/orgs/{org_id}/sip-trunks", { params: { path: { org_id: orgId } }, body })),
    onSuccess: (t) => {
      setAdding(false);
      refresh();
      if (t.status === "ACTIVE") toast.success(`${t.name} is connected`);
      else toast.warning(t.last_error || `${t.name} is saved but not connected yet`);
    },
  });

  function onCreate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim();
    create.mutate({
      name: text("name"),
      host: text("host"),
      port: Number(text("port") || 5060),
      transport: text("transport") as "udp" | "tcp" | "tls",
      auth_mode: text("auth_mode") as "password" | "ip",
      username: text("username"),
      password: text("password"),
      registration: f.get("registration") === "on",
      number_format: text("number_format") as "e164" | "national" | "plain",
      max_channels: Number(text("max_channels") || 2),
      numbers: text("numbers")
        .split(/[\s,]+/)
        .filter(Boolean),
    });
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="space-y-1.5">
          <CardTitle className="flex items-center gap-2 font-heading text-base">
            <Cable className="size-4 text-primary" /> Your own SIP lines
          </CardTitle>
          <CardDescription>
            Use your own phone provider (Exotel, Plivo, Tata, Twilio, your office PBX...). Your provider bills those
            calls; we charge only for AI minutes.
          </CardDescription>
        </div>
        {canManage && (
          <Dialog
            open={adding}
            onOpenChange={(open) => {
              if (!create.isPending) {
                create.reset();
                setAdding(open);
              }
            }}
          >
            <DialogTrigger render={<Button variant="outline" />}>
              <Plus /> Connect a line
            </DialogTrigger>
            <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
              <DialogHeader className="pr-8">
                <DialogTitle>Connect your SIP line</DialogTitle>
                <DialogDescription>
                  Copy these from your provider&apos;s SIP trunk settings. We register with it, and calls to your
                  numbers reach your agents.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={onCreate} className="grid gap-4 sm:grid-cols-2">
                <Field id="name" label="Name" className="sm:col-span-2">
                  <Input id="name" name="name" required maxLength={120} placeholder="Our Exotel line" />
                </Field>
                <Field id="host" label="SIP server">
                  <Input id="host" name="host" required placeholder="sip.provider.com" />
                </Field>
                <Field id="port" label="Port">
                  <Input id="port" name="port" type="number" min={1} max={65535} defaultValue={5060} />
                </Field>
                <Field id="transport" label="Transport">
                  <select id="transport" name="transport" className={selectClass} defaultValue="udp">
                    <option value="udp">UDP</option>
                    <option value="tcp">TCP</option>
                    <option value="tls">TLS</option>
                  </select>
                </Field>
                <Field id="auth_mode" label="Authentication">
                  <select id="auth_mode" name="auth_mode" className={selectClass} defaultValue="password">
                    <option value="password">Username and password</option>
                    <option value="ip">By our IP address</option>
                  </select>
                </Field>
                <Field id="username" label="Username">
                  <Input id="username" name="username" autoComplete="off" />
                </Field>
                <Field id="password" label="Password">
                  <Input id="password" name="password" type="password" autoComplete="new-password" />
                </Field>
                <Field id="number_format" label="Number format the provider wants">
                  <select id="number_format" name="number_format" className={selectClass} defaultValue="e164">
                    <option value="e164">+919876543210</option>
                    <option value="national">09876543210</option>
                    <option value="plain">9876543210</option>
                  </select>
                </Field>
                <Field id="max_channels" label="Calls at once">
                  <Input id="max_channels" name="max_channels" type="number" min={1} max={500} defaultValue={2} />
                </Field>
                <Field id="numbers" label="Your numbers on this line" className="sm:col-span-2">
                  <Input id="numbers" name="numbers" placeholder="+918061234567, +918061234568" className="font-mono" />
                </Field>
                <label className="flex items-center gap-2 text-sm sm:col-span-2">
                  <input type="checkbox" name="registration" defaultChecked className="size-4" />
                  Register with the provider (most need this to send you incoming calls)
                </label>
                {create.error && (
                  <p role="alert" className="text-sm text-destructive sm:col-span-2">
                    {create.error.message}
                  </p>
                )}
                <DialogFooter className="sm:col-span-2">
                  <DialogClose render={<Button type="button" variant="outline" disabled={create.isPending} />}>
                    Cancel
                  </DialogClose>
                  <Button type="submit" disabled={create.isPending}>
                    {create.isPending ? "Connecting…" : "Connect"}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {trunks?.length === 0 && (
          <p className="text-sm text-muted-foreground">
            No own lines. Calls use our phone line and are charged per minute (see Billing).
          </p>
        )}
        {trunks?.map((t) => (
          <Line
            key={t.id}
            orgId={orgId}
            trunk={t}
            numbers={numbers.filter((n) => n.trunk_id === t.id)}
            canManage={canManage}
            onChange={refresh}
          />
        ))}
      </CardContent>
    </Card>
  );
}

function Line({
  orgId,
  trunk,
  numbers,
  canManage,
  onChange,
}: {
  orgId: string;
  trunk: Trunk;
  numbers: PhoneNumber[];
  canManage: boolean;
  onChange: () => void;
}) {
  const confirm = useConfirm();
  const [reach, setReach] = useState<string | null>(null);
  const path = { org_id: orgId, trunk_id: trunk.id };
  const status = STATUS[trunk.status] ?? STATUS.PENDING;

  const check = useMutation({
    mutationFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/sip-trunks/{trunk_id}/state", { params: { path } })),
    onSuccess: (r) => setReach(r.state),
    onError: (e) => toast.error(e.message),
  });
  const reconnect = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/v1/orgs/{org_id}/sip-trunks/{trunk_id}/connect", { params: { path } })),
    onSuccess: (t) => {
      onChange();
      if (t.status === "ACTIVE") toast.success("Connected");
      else toast.error(t.last_error || "Still not connected");
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async () =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/sip-trunks/{trunk_id}", { params: { path } })),
    onSuccess: () => {
      toast.success(`${trunk.name} removed`);
      onChange();
    },
    onError: (e) => toast.error(e.message),
  });
  const addNumber = useMutation({
    mutationFn: async (e164: string) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/sip-trunks/{trunk_id}/numbers", { params: { path }, body: { e164 } }),
      ),
    onSuccess: (n) => {
      toast.success(`${n.e164} added`);
      onChange();
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <div className="rounded-xl border p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{trunk.name}</p>
          <p className="font-mono text-xs text-muted-foreground">
            {trunk.host}:{trunk.port} · {trunk.transport.toUpperCase()} ·{" "}
            {trunk.auth_mode === "ip" ? "IP authentication" : `user ${trunk.username}`} · {trunk.max_channels} at once
          </p>
        </div>
        <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium", status.tone)}>
          <span className="size-1.5 rounded-full bg-current" />
          {status.label}
        </span>
      </div>
      {trunk.last_error && (
        <Alert className="mt-3">
          <AlertDescription>{trunk.last_error}</AlertDescription>
        </Alert>
      )}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {numbers.length === 0 && <span className="text-sm text-muted-foreground">No numbers on this line yet.</span>}
        {numbers.map((n) => (
          <span key={n.id} className="rounded-md bg-muted px-2 py-0.5 font-mono text-xs">
            {n.e164}
          </span>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 border-t pt-3">
        <Button size="sm" variant="outline" onClick={() => check.mutate()} disabled={check.isPending}>
          <Wifi /> Check connection
        </Button>
        {reach && (
          <span className={cn("text-sm", reach === "online" ? "text-success" : "text-muted-foreground")}>
            {reach === "online" ? "Provider reachable" : `Provider ${reach}`}
          </span>
        )}
        {canManage && (
          <>
            <Button size="sm" variant="outline" onClick={() => reconnect.mutate()} disabled={reconnect.isPending}>
              <RefreshCw /> Reconnect
            </Button>
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const input = e.currentTarget.elements.namedItem("e164") as HTMLInputElement;
                if (input.value.trim()) addNumber.mutate(input.value.trim());
                input.value = "";
              }}
            >
              <Input name="e164" aria-label={`Add a number to ${trunk.name}`} placeholder="+918061234567" className="h-8 w-40 font-mono" />
              <Button size="sm" variant="outline" type="submit" disabled={addNumber.isPending}>
                <Plus /> Number
              </Button>
            </form>
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto text-destructive"
              aria-label={`Remove ${trunk.name}`}
              onClick={async () => {
                const ok = await confirm({
                  title: `Remove ${trunk.name}?`,
                  description: "Its numbers are removed too, and agents stop calling or answering on it.",
                  action: "Remove line",
                  destructive: true,
                });
                if (ok) remove.mutate();
              }}
            >
              <Trash2 />
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function Field({
  id,
  label,
  className,
  children,
}: {
  id: string;
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("space-y-1", className)}>
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}
