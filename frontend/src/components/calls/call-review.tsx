"use client";

import { useRef, useState } from "react";
import { Input } from "@/components/ui/input";
import { Download, Copy, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { Segmented } from "@/components/ui/segmented";
import { toast } from "sonner";

import { CallStatusBadge, formatDuration, LIVE_STATUSES } from "@/components/calls/call-status";
import { TranscriptView } from "@/components/calls/transcript";
import { CopyButton } from "@/components/ui/copy-button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { clockFrom, fullDate, humanize, parseDate, inr } from "@/lib/format";
import { useOrgId } from "@/lib/hooks";
import { useCall } from "@/lib/queries/calls";

const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound call", INBOUND: "Inbound call" };

export const END_REASONS: Record<string, string> = {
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

export function CallReview({callId, compact = false}: {callId: string; compact?: boolean}) {
  const orgId = useOrgId()!;
  const audio = useRef<HTMLAudioElement>(null);
  const [tab, setTab] = useState("transcript");
  const [speed, setSpeed] = useState(1);
  const [audioError, setAudioError] = useState(false);

  const [search, setSearch] = useState("");
  const [speaker, setSpeaker] = useState("all");
  const { data: call, error } = useCall(orgId, callId);

  if (error && !call) return <Alert variant="destructive">
    <AlertTitle>Could not load this call</AlertTitle>
    <AlertDescription>{error.message}</AlertDescription>
  </Alert>;
  if (!call) return <Skeleton className="h-96 rounded-xl" />;

  const live = LIVE_STATUSES.has(call.status);
  const metrics = (call.events.findLast((e) => e.type === "metrics")?.payload ?? call.metrics) as Record<string, number | null> | undefined;
  const failure = call.events.find((e) => e.type === "error")?.payload?.message as string | undefined;
  const ended = call.events.findLast((e) => e.type === "ended")?.payload as
    | { sip_status_code?: string; detail?: string }
    | undefined;
  const turns = call.transcript.map((line, i) => ({
    key: String(i),
    seconds: call.started_at ? Math.max(0, (parseDate(line.at).getTime() - parseDate(call.started_at).getTime()) / 1000) : undefined,
    who: line.role === "agent" ? ("agent" as const) : ("person" as const),
    text: line.text,
    time: clockFrom(call.started_at, line.at),
  }));
  const matching = turns.filter(t => (speaker === "all" || t.who === speaker) &&
    t.text.toLowerCase().includes(search.trim().toLowerCase()));
  const timeline = call.events.filter((e) => e.type !== "transcript");
  const extracted = Object.entries(call.result?.extracted ?? {});
  const analysing = !live && !call.analyzed_at && call.started_at;

  async function copyTranscript() {
    const text = call!.transcript.map((l) => `${l.role === "agent" ? "Agent" : "Caller"}: ${l.text}`).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Transcript copied");
    } catch {
      toast.error("Clipboard unavailable. Select the transcript text to copy it.");
    }
  }


  const recording = call.result?.recording_url ? "/api/backend" + call.result.recording_url : null;
  const Heading = compact ? "h2" : "h1";
  function seek(seconds: number) {
    const el = audio.current;
    if (!el) return;
    el.currentTime = Math.min(seconds, Number.isFinite(el.duration) ? el.duration : seconds);
    void el.play().catch(() => toast.error("Press play to hear this part of the call."));
  }

  return (
    <div className="min-w-0 space-y-4 wrap-anywhere">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <Heading className="text-2xl font-semibold tracking-tight wrap-anywhere">
              {call.agent_id ? <Link href={`/orgs/${orgId}/agents/${call.agent_id}`} className="hover:text-primary">{call.agent_name ?? "Agent"}</Link> : "Deleted agent"}
            </Heading>
            <CallStatusBadge status={call.status} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">{DIRECTION[call.direction]} · {fullDate(call.created_at)}</p>
        </div>
        <div className="flex items-center gap-1 text-xs text-muted-foreground">
          <code title={callId}>{callId.slice(0,8)}…</code>
          <CopyButton text={callId} label="Copy call ID" />
        </div>
      </div>
      {(call.from_number || call.to_number) && <p className="text-sm tabular-nums">
        {call.from_number && "From " + call.from_number} {call.to_number && (call.from_number ? " to " : "To ") + call.to_number}
      </p>}
      <dl className="surface grid grid-cols-2 gap-4 p-4 text-sm sm:grid-cols-3 [&_dd]:mt-1 [&_dd]:font-semibold [&_dt]:text-xs [&_dt]:text-muted-foreground">
        <div><dt>Length</dt><dd>{formatDuration(call.duration_s)}</dd></div>
        <div><dt>Average reply</dt><dd>{ms(call.metrics?.avg_reply_ms ?? metrics?.avg_reply_ms)}</dd></div>
        <div><dt>Charge</dt><dd>{call.charge_paise == null ? "—" : inr(call.charge_paise)}</dd></div>
        <div><dt>Outcome</dt><dd>{call.result?.outcome ? humanize(call.result.outcome) : analysing ? "Analyzing…" : "—"}</dd></div>
        <div className="sm:col-span-2"><dt>End reason</dt><dd>{live ? "In progress" : END_REASONS[call.end_reason] ?? humanize(call.end_reason || "—")}
          {ended?.sip_status_code && <span className="ml-2 text-xs text-muted-foreground">SIP {ended.sip_status_code}</span>}
        </dd></div>
      </dl>
      {failure && <Alert variant="destructive"><AlertTitle>The call hit an error</AlertTitle><AlertDescription>{failure}</AlertDescription></Alert>}
      {recording && (
        <section aria-label="Recording player" className={`surface sticky z-10 space-y-2 p-3 ${compact ? "top-0" : "top-14"}`}>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-semibold">Recording</span>
            <span className="hidden text-muted-foreground sm:block">Caller left · Agent right</span>
            <select className="ml-auto rounded-md border bg-card p-1" aria-label="Playback speed" value={speed}
              onChange={e => {
                const value = Number(e.target.value);
                setSpeed(value);
                if (audio.current) audio.current.playbackRate = value;
              }}>
              {[.5,.75,1,1.25,1.5,1.75,2].map(s => <option key={s} value={s}>{s}×</option>)}
            </select>
            <a href={recording} download={`call-${callId}.wav`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline"><Download size={14}/>Download</a>
          </div>
          <audio ref={audio} aria-label="Call recording" controls preload="metadata" src={recording}
            className="h-10 w-full" onRateChange={e => setSpeed(e.currentTarget.playbackRate)} onError={() => setAudioError(true)} onCanPlay={() => setAudioError(false)} />
          {audioError && <p role="alert" className="text-xs text-destructive">This recording could not be loaded.</p>}
        </section>
      )}
      <Segmented value={tab} onChange={setTab} label="Call details" className="flex-wrap" options={[
        { value: "transcript", label: "Transcript" }, { value: "analysis", label: "Analysis" }, { value: "timeline", label: "Timeline" },
      ]} />
      <div role="tabpanel" aria-label={tab} className="space-y-4">
        {tab === "transcript" && (
          <section className="surface p-4">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-semibold">Transcript</h3>
              {!!turns.length && <Button variant="ghost" size="sm" onClick={copyTranscript}><Copy /> Copy all</Button>}
            </div>
            {!!turns.length && (
              <div className="mb-5 space-y-2 border-b pb-4">
                <div className="flex flex-wrap gap-2">
                  <Input type="search" aria-label="Search transcript" placeholder="Search transcript" className="min-w-36 flex-1"
                    value={search} onChange={e => setSearch(e.target.value)} />
                  <select aria-label="Speaker" className="h-10 rounded-lg border border-input bg-card px-2 text-sm" value={speaker} onChange={e => setSpeaker(e.target.value)}>
                    <option value="all">Both speakers</option>
                    <option value="agent">Agent</option>
                    <option value="person">Caller</option>
                  </select>
                </div>
                {(search || speaker !== "all") && <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span role="status">{matching.length} of {turns.length} messages</span>
                  <Button variant="link" size="sm" onClick={() => { setSpeaker("all"); setSearch(""); }}>Reset</Button>
                </div>}
              </div>
            )}
            <TranscriptView
              turns={matching}
              onSeek={recording && !audioError ? seek : undefined}
              empty={turns.length ? "No messages match these filters." : live ? "The transcript appears here as people talk." : "Nobody spoke on this call."}
              footer={
                live && (
                  <li className="flex items-center gap-2 pl-10 text-xs text-muted-foreground">
                    <Loader2 className="size-3.5 animate-spin" /> Listening…
                  </li>
                )
              }
            />
          </section>
        )}
        {tab === "analysis" && <>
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

        </>}
        {tab === "timeline" && <>
          {!timeline.length && <p className="surface p-4 text-sm text-muted-foreground">No events for this call.</p>}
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
        </>}
      </div>
    </div>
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
