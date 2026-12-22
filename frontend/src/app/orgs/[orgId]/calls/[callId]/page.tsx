"use client";

import { ArrowLeft, Copy, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { toast } from "sonner";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { TranscriptView } from "@/components/calls/transcript";
import { StatTile } from "@/components/charts/stats";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { clockFrom, fullDate, humanize } from "@/lib/format";
import { useOrgId } from "@/lib/hooks";
import { useCall } from "@/lib/queries/calls";

const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound call", INBOUND: "Inbound call" };

const END_REASONS: Record<string, string> = {
  participant_disconnected: "Caller hung up",
  busy: "Busy or declined",
  no_answer: "No answer",
  voicemail: "Answering machine",
  dial_failed: "Could not connect",
  dispatch_failed: "Agent could not be started",
  agent_did_not_join: "Agent did not join",
  technical_error: "Technical problem",
  runtime_error: "Technical problem",
  no_response: "Nobody spoke",
  caller_silent: "Caller went quiet",
  error: "Error",
};

const EVENT_LABELS: Record<string, string> = {
  ringing: "Ringing",
  answered: "Answered",
  step: "Moved to the next step",
  tool: "Used a tool",
  transfer: "Transferred",
  voicemail: "Answering machine detected",
  metrics: "Latency measured",
  warning: "Problem during the call",
  error: "Error",
  ended: "Call ended",
};

/** One line per event; tool and transfer events say which. */
function eventLabel(type: string, payload: Record<string, unknown>): string {
  if (type === "warning") {
    const part = { llm: "AI model", tts: "Voice", stt: "Speech recognition" }[String(payload.part)] ?? "Provider";
    return `${part} problem: ${String(payload.message ?? "")}`;
  }
  if (type === "tool" && typeof payload.name === "string") {
    return payload.name === "search_knowledge" ? "Searched the knowledge base" : `Used ${humanize(payload.name)}`;
  }
  if (type === "transfer") return payload.ok === false ? `Transfer to ${String(payload.to)} failed` : `Transferred to ${String(payload.to)}`;
  return EVENT_LABELS[type] ?? humanize(type);
}

export default function CallPage() {
  const orgId = useOrgId()!;
  const { callId } = useParams<{ callId: string }>();

  const { data: call, error } = useCall(orgId, callId);

  const back = (
    <Link
      href={`/orgs/${orgId}/calls`}
      className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4" /> All calls
    </Link>
  );

  if (error) {
    return (
      <>
        {back}
        <Alert variant="destructive">
          <AlertTitle>Could not load this call</AlertTitle>
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      </>
    );
  }
  if (!call) {
    return (
      <>
        {back}
        <Skeleton className="mb-6 h-10 w-72" />
        <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-[104px] rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-96 rounded-xl" />
      </>
    );
  }

  const live = LIVE_STATUSES.has(call.status);
  const metrics = call.events.findLast((e) => e.type === "metrics")?.payload as Record<string, number | null> | undefined;
  const failure = call.events.find((e) => e.type === "error")?.payload?.message as string | undefined;
  const ended = call.events.findLast((e) => e.type === "ended")?.payload as
    | { sip_status_code?: string; detail?: string }
    | undefined;
  const turns = call.transcript.map((line, i) => ({
    key: String(i),
    who: line.role === "agent" ? ("agent" as const) : ("person" as const),
    text: line.text,
    time: clockFrom(call.started_at, line.at),
  }));
  const timeline = call.events.filter((e) => e.type !== "transcript");
  const extracted = Object.entries(call.result?.extracted ?? {});
  const analysing = !live && !call.analyzed_at && call.started_at;

  function copyTranscript() {
    const text = call!.transcript.map((l) => `${l.role === "agent" ? "Agent" : "Caller"}: ${l.text}`).join("\n");
    navigator.clipboard.writeText(text).then(() => toast.success("Transcript copied"));
  }

  return (
    <>
      {back}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-3xl font-extrabold tracking-tight">
              {call.agent_id ? (
                <Link href={`/orgs/${orgId}/agents/${call.agent_id}`} className="hover:text-primary">
                  {call.agent_name}
                </Link>
              ) : (
                "Deleted agent"
              )}
            </h1>
            <CallStatusBadge status={call.status} />
          </div>
          <p className="mt-1.5 text-sm text-muted-foreground">
            {DIRECTION[call.direction] ?? call.direction}
            {call.to_number && (
              <>
                {" "}
                to <span className="font-mono text-foreground">{call.to_number}</span>
                {call.from_number && <> from <span className="font-mono">{call.from_number}</span></>}
              </>
            )}{" "}
            · {fullDate(call.created_at)}
          </p>
        </div>
      </div>

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Length" value={formatDuration(call.duration_s)} hint={live ? "Still running" : undefined} />
        <StatTile
          label="Reply time"
          value={metrics?.avg_reply_ms != null ? `${(metrics.avg_reply_ms / 1000).toFixed(1)} s` : "—"}
          hint="Average, from end of speech to agent voice"
        />
        <StatTile
          label="Outcome"
          value={<span className="text-2xl">{call.result?.outcome ? humanize(call.result.outcome) : "—"}</span>}
          hint={analysing ? "Analysing…" : undefined}
        />
        <StatTile
          label="Ended"
          value={<span className="text-2xl">{live ? "—" : (END_REASONS[call.end_reason] ?? humanize(call.end_reason || "—"))}</span>}
          hint={ended?.sip_status_code ? `SIP ${ended.sip_status_code}` : undefined}
        />
      </div>

      {failure && (
        <Alert variant="destructive" className="mb-6">
          <AlertTitle>The call hit an error</AlertTitle>
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="font-heading text-base">Transcript</CardTitle>
            {call.transcript.length > 0 && (
              <Button variant="ghost" size="sm" onClick={copyTranscript}>
                <Copy /> Copy
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {call.result?.recording_url && (
              <div className="mb-4 space-y-1">
                {/* Through the console's proxy, which adds the member's sign-in. Left ear: caller, right ear: agent. */}
                <audio
                  controls
                  preload="none"
                  src={`/api/backend${call.result.recording_url}`}
                  className="w-full"
                  aria-label="Call recording"
                />
                <p className="text-xs text-muted-foreground">
                  Recording: caller on the left, agent on the right.{" "}
                  <a className="underline" href={`/api/backend${call.result.recording_url}`} download>
                    Download
                  </a>
                </p>
              </div>
            )}
            <TranscriptView
              turns={turns}
              empty={live ? "The transcript appears here as people talk." : "Nobody spoke on this call."}
              footer={
                live && (
                  <li className="flex items-center gap-2 pl-10 text-xs text-muted-foreground">
                    <Loader2 className="size-3.5 animate-spin" /> Listening…
                  </li>
                )
              }
            />
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 font-heading text-base">
                <Sparkles className="size-4 text-primary" /> Summary
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
              {call.result?.summary ? (
                <p className="leading-relaxed">{call.result.summary}</p>
              ) : (
                <p className="text-muted-foreground">
                  {live
                    ? "A summary is written when the call ends."
                    : analysing
                      ? "Analysing the call…"
                      : "No summary for this call."}
                </p>
              )}
              {extracted.length > 0 && (
                <dl className="divide-y rounded-lg border">
                  {extracted.map(([k, v]) => (
                    <div key={k} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 px-3 py-2">
                      <dt className="truncate text-muted-foreground">{humanize(k)}</dt>
                      <dd className="font-medium break-words">
                        {v === null ? "—" : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </CardContent>
          </Card>

          {metrics && (
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Latency per reply</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <LatencyRow label="Noticed end of speech" ms={metrics.avg_end_of_utterance_ms} max={metrics.avg_reply_ms} />
                <LatencyRow label="First word from the model" ms={metrics.avg_llm_ttft_ms} max={metrics.avg_reply_ms} />
                <LatencyRow label="First audio from the voice" ms={metrics.avg_tts_ttfb_ms} max={metrics.avg_reply_ms} />
                <div className="flex justify-between border-t pt-3 font-medium">
                  <span>Total reply time</span>
                  <span className="tabular-nums">{ms(metrics.avg_reply_ms)}</span>
                </div>
              </CardContent>
            </Card>
          )}

          {timeline.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="font-heading text-base">Timeline</CardTitle>
              </CardHeader>
              <CardContent>
                <ol className="relative space-y-3 border-l pl-5 text-sm">
                  {timeline.map((e) => (
                    <li key={e.id} className="relative">
                      <span
                        className={`absolute top-1.5 -left-[24.5px] size-2 rounded-full ring-4 ring-card ${
                          e.type === "error" ? "bg-destructive" : e.type === "warning" ? "bg-amber-500" : e.type === "ended" ? "bg-muted-foreground" : "bg-primary"
                        }`}
                      />
                      <div className="flex justify-between gap-3">
                        <span>{eventLabel(e.type, e.payload)}</span>
                        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                          {clockFrom(call.started_at ?? call.created_at, e.at)}
                        </span>
                      </div>
                    </li>
                  ))}
                </ol>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function ms(value: number | null | undefined) {
  return value == null ? "—" : `${value} ms`;
}

function LatencyRow({ label, ms: value, max }: { label: string; ms: number | null | undefined; max: number | null | undefined }) {
  const pct = value != null && max ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums">{ms(value)}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
