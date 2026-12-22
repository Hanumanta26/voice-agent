"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Headphones, Loader2, Mic, MicOff, PhoneOff } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { VoiceOrb } from "@/components/voice-orb";
import { TranscriptView } from "@/components/calls/transcript";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { clockFrom } from "@/lib/format";
import { qk } from "@/lib/queries/keys";
import { cn } from "@/lib/utils";
import { useOrg } from "@/lib/queries/org";
import { useVoiceCall } from "@/lib/voice/use-voice-call";

type Session = { callId: string; url: string; limit: number; token: string };

// How long to wait for the agent's first state before telling the user the voice runtime is not answering.
const AGENT_JOIN_TIMEOUT_MS = 15_000;

/** Talk to an agent's live version from the browser, streaming audio to our voice runtime. */
export function TestCall({ orgId, agentId, disabled, overrides }: { orgId: string; agentId: string; disabled?: boolean; overrides?: Schemas["CallOverrides"] }) {
  const qc = useQueryClient();
  const { data: org } = useOrg(orgId);
  const [session, setSession] = useState<Session | null>(null);
  const [lastCallId, setLastCallId] = useState<string | null>(null);

  const start = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/test-call", {
          params: { path: { org_id: orgId, agent_id: agentId } }, body: overrides,
        }),
      ),
    onSuccess: (r) => {
      setSession({ callId: r.call_id, url: r.media_url, token: r.token, limit: r.max_duration_s });
      void qc.invalidateQueries({ queryKey: qk.org.detail(orgId) });
    },
    onError: (e) => toast.error(e.message),
  });

  async function end() {
    if (!session) return;
    const { callId } = session;
    setSession(null);
    setLastCallId(callId);
    await api.POST("/v1/orgs/{org_id}/calls/{call_id}/hangup", { params: { path: { org_id: orgId, call_id: callId } } });
    void qc.invalidateQueries({queryKey:qk.org.detail(orgId)});
    // The agent posts the transcript as it shuts down; refresh a moment later to pick it up.
    setTimeout(() => qc.invalidateQueries({ queryKey: qk.calls.all(orgId) }), 1500);
  }

  return (
    <Card className="overflow-hidden">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-heading text-base">
          <Headphones className="size-4 text-primary" /> Test call
        </CardTitle>
        <CardDescription>Talk to the live version in your browser. Use headphones to avoid echo.</CardDescription>
      </CardHeader>
      <CardContent>
        {session ? (
          <InCall key={session.callId} url={session.url} token={session.token} limit={session.limit} onEnded={end} />
        ) : (
          <div className="soft-grid flex flex-col items-center gap-3 rounded-xl bg-background px-4 py-4 sm:gap-4 sm:py-6 text-center">
            <div className="voice-stage w-24 rounded-full sm:w-28"><VoiceOrb /></div>
            <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">Your microphone audio is processed by AI providers and a transcript is saved in your workspace.
              {org?.record_calls && <strong className="mt-2 block text-warning">This workspace also records both sides of the call.</strong>}
            </p>
            <Button className="rounded-full px-6" size="lg" onClick={() => start.mutate()} disabled={disabled || start.isPending}>
              {start.isPending ? <Loader2 className="animate-spin" /> : <Mic />}
              {start.isPending ? "Starting…" : "Start test call"}
            </Button>
            {disabled && <p className="text-sm text-muted-foreground">Save a version of this agent first.</p>}
            {lastCallId && (
              <p className="text-sm text-muted-foreground">
                Call ended.{" "}
                <Link className="font-medium text-primary hover:underline" href={`/orgs/${orgId}/calls/${lastCallId}`}>
                  Open the transcript and summary
                </Link>
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

const STATE_TEXT: Record<string, { label: string; tone: string }> = {
  connecting: { label: "Connecting", tone: "text-muted-foreground" },
  listening: { label: "Listening", tone: "text-success" },
  thinking: { label: "Thinking", tone: "text-warning" },
  speaking: { label: "Speaking", tone: "text-live" },
  ended: { label: "Call ended", tone: "text-muted-foreground" },
};

const BARS = 23;

export function InCall({
  url,
  token,
  limit,
  onEnded,
}: {
  url: string;
  token: string;
  limit: number;
  onEnded?: (reason: string) => void;
}) {
  const { state, lines, levels, muted, error, setMuted, hangup } = useVoiceCall({ url, token, onEnded });
  const [late, setLate] = useState(false);
  const [startedAt] = useState(() => Date.now());
  const [now, setNow] = useState(startedAt);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (state !== "connecting") return;
    const timer = setTimeout(() => setLate(true), AGENT_JOIN_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [state]);

  useEffect(() => {
    if (error) toast.error(error);
  }, [error]);

  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [lines]);

  const shown = STATE_TEXT[state] ?? { label: state, tone: "text-muted-foreground" };
  const elapsed = Math.floor((now - startedAt) / 1000);
  const turns = lines.map((l) => ({
    key: l.key,
    who: l.who,
    text: l.text,
    pending: !l.final,
    time: clockFrom(new Date(startedAt).toISOString(), new Date(l.at).toISOString()),
  }));
  // The agent's voice drives the bars while it speaks, the caller's microphone otherwise.
  const level = Math.min(1, (state === "speaking" ? levels.agent : levels.mic) * 6);

  return (
    <div className="space-y-4">
      <div className="rounded-xl bg-muted/50 p-4">
        <div className="flex items-center justify-between text-sm">
          <span className={cn("inline-flex items-center gap-2 font-medium", shown.tone)} aria-live="polite">
            <span className="relative flex size-2">
              <span className="absolute inset-0 rounded-full bg-current opacity-60 motion-safe:animate-ping" />
              <span className="relative size-2 rounded-full bg-current" />
            </span>
            {shown.label}
          </span>
          <span className="font-mono text-muted-foreground tabular-nums">
            {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")} of {Math.floor(limit / 60)}:
            {String(limit % 60).padStart(2, "0")}
          </span>
        </div>
        <div className="my-5 flex h-20 items-center justify-center gap-1 text-primary" aria-hidden="true">
          {Array.from({ length: BARS }, (_, i) => {
            const shape = (.68 + .32 * Math.cos(i * 2)) * Math.sin((i + 1) * Math.PI / (BARS + 1));
            return (
              <span
                key={i}
                className="w-1.5 rounded-full bg-current transition-all duration-100"
                style={{ height: `${10 + level * shape * 54}px`, opacity: 0.25 + level * 0.75 }}
              />
            );
          })}
        </div>
        <div className="flex justify-center gap-3">
          <Button variant="outline" size="lg" aria-pressed={muted} onClick={() => setMuted(!muted)}>
            {muted ? <MicOff /> : <Mic />}
            {muted ? "Unmute" : "Mute"}
          </Button>
          <Button variant="destructive" size="lg" onClick={hangup}>
            <PhoneOff /> Hang up
          </Button>
        </div>
      </div>

      {late && state === "connecting" && (
        <Alert>
          <AlertTitle>The agent has not answered</AlertTitle>
          <AlertDescription>
            Hang up and try again. If this continues, ask your administrator to check the voice service.
          </AlertDescription>
        </Alert>
      )}

      <div className="max-h-96 overflow-y-auto rounded-xl border p-4">
        <TranscriptView turns={turns} empty="The transcript appears here as you talk." />
        <div ref={bottom} />
      </div>
    </div>
  );
}
