"use client";

import {
  BarVisualizer,
  LiveKitRoom,
  RoomAudioRenderer,
  useLocalParticipant,
  useRoomContext,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Headphones, Loader2, Mic, MicOff, PhoneOff } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { TranscriptView } from "@/components/calls/transcript";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { clockFrom } from "@/lib/format";
import { cn } from "@/lib/utils";
import { qk } from "@/lib/queries/keys";

type Session = { callId: string; url: string; limit: number; token: string };

// How long to wait for the agent runtime to join before telling the user it is not running.
const AGENT_JOIN_TIMEOUT_MS = 15_000;

/** Talk to an agent's live version from the browser over LiveKit WebRTC. */
export function TestCall({ orgId, agentId, disabled, overrides }: { orgId: string; agentId: string; disabled?: boolean; overrides?: Schemas["CallOverrides"] }) {
  const qc = useQueryClient();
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
      setSession({ callId: r.call_id, url: r.livekit_url, token: r.token, limit: r.max_duration_s });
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
          <LiveKitRoom
            serverUrl={session.url}
            token={session.token}
            connect
            audio
            video={false}
            onDisconnected={end}
            onError={(e) => {toast.error(e.message); void end();}}
            onMediaDeviceFailure={() => toast.error("Microphone unavailable. Allow microphone access in your browser and try again.")}
          >
            <RoomAudioRenderer />
            <InCall limit={session.limit} />
          </LiveKitRoom>
        ) : (
          <div className="flex flex-col items-center gap-4 rounded-xl border border-dashed px-6 py-8 text-center">
            <span className="grid size-14 place-items-center rounded-full bg-primary/10 text-primary">
              <Mic className="size-6" />
            </span>
            <p className="text-sm text-muted-foreground">Your microphone audio is processed by AI providers and a transcript is saved in your workspace.</p>
            <Button size="lg" onClick={() => start.mutate()} disabled={disabled || start.isPending}>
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
  initializing: { label: "Agent is starting", tone: "text-muted-foreground" },
  "pre-connect-buffering": { label: "Agent is starting", tone: "text-muted-foreground" },
  idle: { label: "Ready", tone: "text-muted-foreground" },
  listening: { label: "Listening", tone: "text-success" },
  thinking: { label: "Thinking", tone: "text-warning" },
  speaking: { label: "Speaking", tone: "text-live" },
  failed: { label: "Agent failed", tone: "text-destructive" },
  disconnected: { label: "Disconnected", tone: "text-muted-foreground" },
};

export function InCall({limit}: {limit:number}) {
  const room = useRoomContext();
  const { state, audioTrack, agent } = useVoiceAssistant();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const transcriptions = useTranscriptions();
  const [agentLate, setAgentLate] = useState(false);
  const [startedAt] = useState(() => Date.now());
  const [now, setNow] = useState(startedAt);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (agent) return;
    const timer = setTimeout(() => setAgentLate(true), AGENT_JOIN_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [agent]);

  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [transcriptions]);

  const shown = STATE_TEXT[agent ? state : "connecting"] ?? { label: state, tone: "text-muted-foreground" };
  const elapsed = Math.floor((now - startedAt) / 1000);
  const turns = transcriptions.map((t) => ({
    key: t.streamInfo.id,
    who: t.participantInfo.identity === localParticipant.identity ? ("person" as const) : ("agent" as const),
    text: t.text,
    time: clockFrom(new Date(startedAt).toISOString(), new Date(t.streamInfo.timestamp).toISOString()),
  }));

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
            {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")} of {Math.floor(limit/60)}:{String(limit%60).padStart(2,"0")}
          </span>
        </div>
        <div className="my-3 h-16 text-primary [&_.lk-audio-bar]:w-2.5 [&_.lk-audio-bar]:min-h-2.5 [&_.lk-audio-bar]:rounded-full [&_.lk-audio-bar]:bg-current [&_.lk-audio-bar]:opacity-25 [&_.lk-audio-bar]:transition-all [&_.lk-audio-bar[data-lk-highlighted=true]]:opacity-100">
          <BarVisualizer
            state={state}
            track={audioTrack}
            barCount={9}
            className="flex h-full items-center justify-center gap-2"
          />
        </div>
        <div className="flex justify-center gap-3">
          <Button
            variant="outline"
            size="lg"
            aria-pressed={!isMicrophoneEnabled}
            onClick={() => localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}
          >
            {isMicrophoneEnabled ? <Mic /> : <MicOff />}
            {isMicrophoneEnabled ? "Mute" : "Unmute"}
          </Button>
          <Button variant="destructive" size="lg" onClick={() => room.disconnect()}>
            <PhoneOff /> Hang up
          </Button>
        </div>
      </div>

      {agentLate && !agent && (
        <Alert>
          <AlertTitle>The agent has not joined</AlertTitle>
          <AlertDescription>
            Check that the agent runtime is running: in <code>backend/agent</code> run{" "}
            <code>uv run python -m livekit.agents start main.py</code>, and that its provider keys are set.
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
