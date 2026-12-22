"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, PhoneCall, Smartphone } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api/client";
import { useMe } from "@/lib/hooks";
import { useOrg } from "@/lib/queries/org";
import { useCall } from "@/lib/queries/calls";
import { qk } from "@/lib/queries/keys";

const STATUS_TEXT: Record<string, string> = {
  QUEUED: "Placing the call…",
  RINGING: "Ringing. Pick up your phone.",
  IN_PROGRESS: "On the call. Talk to your agent.",
};

/** "+919876543210" -> "+91 98765 43210" */
function pretty(phone: string) {
  return /^\+91\d{10}$/.test(phone) ? `+91 ${phone.slice(3, 8)} ${phone.slice(8)}` : phone;
}

/**
 * Hear the agent on a real phone. First we prove the number is yours: we call it and read out a code. After that
 * the agent can call that number (and, in a trial, only that number).
 */
export function CallMyPhone({ orgId, agentId }: { orgId: string; agentId: string }) {
  const { data: me } = useMe();
  const { data: org } = useOrg(orgId);
  const qc = useQueryClient();
  const [pendingPhone, setPendingPhone] = useState<string | null>(null);
  const [changing, setChanging] = useState(false);
  const [callId, setCallId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const verified = me?.verified_phone ?? "";

  async function sendCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const phone = String(new FormData(event.currentTarget).get("phone") ?? "");
    setBusy(true);
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/phone-verification", {
      params: { path: { org_id: orgId } },
      body: { phone },
    });
    setBusy(false);
    if (failed || !data) return setError(errorMessage(failed));
    setPendingPhone(data.phone);
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code") ?? "").trim();
    setBusy(true);
    setError(null);
    const { error: failed } = await api.POST("/v1/orgs/{org_id}/phone-verification/confirm", {
      params: { path: { org_id: orgId } },
      body: { code },
    });
    setBusy(false);
    if (failed) return setError(errorMessage(failed));
    setPendingPhone(null);
    setChanging(false);
    await qc.invalidateQueries({ queryKey: qk.me });
  }

  async function callMe() {
    setBusy(true);
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/call-me", {
      params: { path: { org_id: orgId, agent_id: agentId } },
    });
    setBusy(false);
    if (failed || !data) return setError(errorMessage(failed));
    setCallId(data.id);
    void qc.invalidateQueries({ queryKey: qk.calls.all(orgId) });
  }

  const step = pendingPhone ? "code" : verified && !changing ? "ready" : "number";
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-semibold">
          <Smartphone className="size-4 text-primary" aria-hidden="true" /> Call my phone
        </CardTitle>
        <CardDescription>Test the saved agent on your verified number. Browser overrides only apply to browser calls.
          {org?.record_calls && <strong className="mt-2 block text-warning">Call recording is enabled.</strong>}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {step === "number" && (
          <form onSubmit={sendCode} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="verify-phone">Your mobile number</Label>
              <Input id="verify-phone" name="phone" type="tel" required autoComplete="tel" placeholder="+91 98765 43210" defaultValue={verified} />
              <p className="text-xs text-muted-foreground">We call it once and read out a 6-digit code, to check the number is yours.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>
                {busy && <Loader2 className="animate-spin" aria-hidden="true" />}
                Call me with a code
              </Button>
              {changing && (
                <Button type="button" variant="ghost" onClick={() => setChanging(false)}>
                  Cancel
                </Button>
              )}
            </div>
          </form>
        )}

        {step === "code" && (
          <form onSubmit={confirm} className="space-y-3">
            <p role="status">
              Calling <span className="font-medium">{pretty(pendingPhone!)}</span>. Answer and note the code.
            </p>
            <div className="space-y-1.5">
              <Label htmlFor="verify-code">Code you heard</Label>
              <Input id="verify-code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required className="w-40 font-mono tracking-widest" />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>
                {busy && <Loader2 className="animate-spin" aria-hidden="true" />}
                Verify
              </Button>
              <Button type="button" variant="ghost" onClick={() => setPendingPhone(null)}>
                Use another number
              </Button>
            </div>
          </form>
        )}

        {step === "ready" && (
          <>
            <p className="flex flex-wrap items-center gap-2">
              <CheckCircle2 className="size-4 text-primary" aria-hidden="true" />
              <span className="font-medium">{pretty(verified)}</span>
              <button type="button" onClick={() => setChanging(true)} className="text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
                Change
              </button>
            </p>
            {callId ? (
              <CallProgress orgId={orgId} callId={callId} onDone={() => setCallId(null)} />
            ) : (
              <Button onClick={callMe} disabled={busy}>
                {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : <PhoneCall aria-hidden="true" />}
                Call my phone
              </Button>
            )}
          </>
        )}

        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function CallProgress({ orgId, callId, onDone }: { orgId: string; callId: string; onDone: () => void }) {
  const { data: call } = useCall(orgId, callId);
  const status = call?.status ?? "QUEUED";
  const live = status in STATUS_TEXT;
  return (
    <div role="status" className="space-y-2">
      {live ? (
        <p className="flex items-center gap-2">
          <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
          {STATUS_TEXT[status]}
        </p>
      ) : (
        <>
          <p>{status === "FAILED" ? `The call did not connect${call?.end_reason ? ` (${call.end_reason.replaceAll("_", " ")})` : ""}.` : "Call ended."}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" nativeButton={false} render={<Link href={`/orgs/${orgId}/calls/${callId}`} />}>
              See transcript
            </Button>
            <Button variant="ghost" size="sm" onClick={onDone}>
              Call again
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
