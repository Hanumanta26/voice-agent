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
import { Mic, PhoneOff } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";

type Session = { callId: string; url: string; token: string };

// How long to wait for the agent runtime to join before telling the user it is not running.
const AGENT_JOIN_TIMEOUT_MS = 15_000;

/** Talk to an agent's live version from the browser over LiveKit WebRTC. */
export function TestCall({ orgId, agentId, disabled }: { orgId: string; agentId: string; disabled?: boolean }) {
  const qc = useQueryClient();
  const [session, setSession] = useState<Session | null>(null);
  const [lastCallId, setLastCallId] = useState<string | null>(null);

  const start = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/test-call", {
          params: { path: { org_id: orgId, agent_id: agentId } },
        }),
      ),
    onSuccess: (r) => setSession({ callId: r.call_id, url: r.livekit_url, token: r.token }),
    onError: (e) => toast.error(e.message),
  });

  async function end() {
    if (!session) return;
    const { callId } = session;
    setSession(null);
    setLastCallId(callId);
    await api.POST("/v1/orgs/{org_id}/calls/{call_id}/hangup", { params: { path: { org_id: orgId, call_id: callId } } });
    // The agent posts the transcript as it shuts down; refresh a moment later to pick it up.
    setTimeout(() => qc.invalidateQueries({ queryKey: ["calls", orgId] }), 1500);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Test call</CardTitle>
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
            onError={(e) => toast.error(e.message)}
          >
            <RoomAudioRenderer />
            <InCall />
          </LiveKitRoom>
        ) : (
          <div className="space-y-3">
            <Button onClick={() => start.mutate()} disabled={disabled || start.isPending}>
              <Mic className="size-4" /> {start.isPending ? "Starting…" : "Start test call"}
            </Button>
            {lastCallId && (
              <p className="text-sm text-muted-foreground">
                Call ended.{" "}
                <Link className="underline" href={`/orgs/${orgId}/calls/${lastCallId}`}>
                  Open the call log
                </Link>
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function InCall() {
  const room = useRoomContext();
  const { state, audioTrack, agent } = useVoiceAssistant();
  const { localParticipant } = useLocalParticipant();
  const transcriptions = useTranscriptions();
  const [agentLate, setAgentLate] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (agent) return;
    const timer = setTimeout(() => setAgentLate(true), AGENT_JOIN_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [agent]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [transcriptions]);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Badge variant="secondary">{agent ? state : "waiting for agent"}</Badge>
        <div className="h-10 flex-1">
          <BarVisualizer state={state} track={audioTrack} barCount={7} className="h-full" />
        </div>
        <Button variant="destructive" onClick={() => room.disconnect()}>
          <PhoneOff className="size-4" /> Hang up
        </Button>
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

      <div className="max-h-80 space-y-2 overflow-y-auto rounded-md border p-3 text-sm">
        {transcriptions.length === 0 && <p className="text-muted-foreground">The transcript appears here as you talk.</p>}
        {transcriptions.map((t) => {
          const mine = t.participantInfo.identity === localParticipant.identity;
          return (
            <p key={t.streamInfo.id}>
              <span className="font-medium">{mine ? "You" : "Agent"}: </span>
              {t.text}
            </p>
          );
        })}
        <div ref={bottom} />
      </div>
    </div>
  );
}
