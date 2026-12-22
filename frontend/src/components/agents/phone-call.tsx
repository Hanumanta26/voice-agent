"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PhoneOutgoing } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, unwrap } from "@/lib/api/client";
import { humanize } from "@/lib/format";
import { qk } from "@/lib/queries/keys";

/** Accepts "98765 43210", "09876543210" or "+91 98765-43210" and returns +919876543210. */
export function toIndianE164(raw: string): string {
  const digits = raw.replace(/\D/g, "").replace(/^0+/, "");
  return digits.length === 10 ? `+91${digits}` : `+${digits}`;
}

/** The {placeholders} an agent uses, which must be filled before it calls. {company} defaults to the workspace name. */
export function placeholdersIn(version: unknown): string[] {
  const { first_message, prompt, flow_graph, voicemail } = (version ?? {}) as Record<string, unknown>;
  const text = JSON.stringify([first_message, prompt, flow_graph, voicemail]);
  const names = [...text.matchAll(/\{([A-Za-z_]\w*)\}/g)].map((m) => m[1]);
  return [...new Set(names)].filter((n) => n !== "company");
}

/** Ring a real phone with the agent's live version, through the Jio trunk. */
export function PhoneCall({
  orgId,
  agentId,
  fields = [],
  disabled,
}: {
  orgId: string;
  agentId: string;
  fields?: string[];
  disabled?: boolean;
}) {
  const router = useRouter();
  const qc = useQueryClient();

  const call = useMutation({
    mutationFn: async ({ to_number, variables }: { to_number: string; variables: Record<string, string> }) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/phone-call", {
          params: { path: { org_id: orgId, agent_id: agentId } },
          body: { to_number, variables },
        }),
      ),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: qk.calls.all(orgId) });
      toast.success(`Calling ${c.to_number}…`);
      router.push(`/orgs/${orgId}/calls/${c.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const number = toIndianE164(String(data.get("to_number") ?? ""));
    if (!/^\+91[6-9]\d{9}$/.test(number)) {
      toast.error("Enter an Indian mobile number, e.g. 98765 43210");
      return;
    }
    const variables = Object.fromEntries(fields.map((f) => [f, String(data.get(`var_${f}`) ?? "").trim()]));
    call.mutate({ to_number: number, variables });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-heading text-base">
          <PhoneOutgoing className="size-4 text-primary" /> Call a phone
        </CardTitle>
        <CardDescription>The agent rings this mobile from our Jio line and speaks first when it is answered.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="flex flex-wrap items-end gap-3">
          <div className="min-w-48 flex-1 space-y-1">
            <Label htmlFor="to_number">Mobile number</Label>
            <Input id="to_number" name="to_number" inputMode="tel" placeholder="98765 43210" required className="h-10 font-mono" />
          </div>
          {fields.map((f) => (
            <div key={f} className="min-w-40 flex-1 space-y-1">
              <Label htmlFor={`var_${f}`}>{humanize(f)}</Label>
              <Input id={`var_${f}`} name={`var_${f}`} required pattern=".*\S.*" title="Needed: the agent says this" className="h-10" />
            </div>
          ))}
          <Button type="submit" size="lg" disabled={disabled || call.isPending}>
            <PhoneOutgoing className="size-4" /> {call.isPending ? "Dialling…" : "Call"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
