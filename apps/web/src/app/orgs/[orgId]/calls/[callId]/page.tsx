"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";

import { CallStatusBadge, formatDuration } from "@/components/calls/call-status";
import { PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

const LIVE = new Set(["QUEUED", "RINGING", "IN_PROGRESS"]);

const END_REASONS: Record<string, string> = {
  participant_disconnected: "Caller hung up",
  busy: "Busy or declined",
  no_answer: "No answer",
  dial_failed: "Could not connect",
  dispatch_failed: "Agent could not be started",
  agent_did_not_join: "Agent did not join",
  error: "Error",
};

export default function CallPage() {
  const orgId = useOrgId()!;
  const { callId } = useParams<{ callId: string }>();

  const { data: call, error } = useQuery({
    queryKey: ["calls", orgId, callId],
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls/{call_id}", { params: { path: { org_id: orgId, call_id: callId } } })),
    // Keep the transcript fresh while the call is still running.
    // Keep polling until the post-call analysis is in.
    refetchInterval: (q) => (q.state.data && (LIVE.has(q.state.data.status) || !q.state.data.analyzed_at) ? 2000 : false),
  });

  if (error) return <p className="text-sm text-muted-foreground">{error.message}</p>;
  if (!call) return <p className="text-sm text-muted-foreground">Loading…</p>;

  const metrics = call.events.findLast((e) => e.type === "metrics")?.payload as Record<string, number | null> | undefined;
  const failure = call.events.find((e) => e.type === "error")?.payload?.message as string | undefined;
  const ended = call.events.findLast((e) => e.type === "ended")?.payload as { sip_status_code?: string; detail?: string } | undefined;

  return (
    <>
      <PageHeader
        title={`Call with ${call.agent_name ?? "deleted agent"}`}
        description={new Date(call.created_at).toLocaleString()}
        action={<CallStatusBadge status={call.status} />}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Transcript</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {call.transcript.length === 0 && <p className="text-muted-foreground">No transcript.</p>}
            {call.transcript.map((line, i) => (
              <div key={i} className={line.role === "agent" ? "pr-8" : "pl-8 text-right"}>
                <div className="text-xs text-muted-foreground">
                  {line.role === "agent" ? "Agent" : "Caller"} · {new Date(line.at).toLocaleTimeString()}
                </div>
                <div className={`inline-block rounded-lg px-3 py-2 ${line.role === "agent" ? "bg-muted" : "bg-primary text-primary-foreground"}`}>
                  {line.text}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <div className="space-y-6">
          {call.result && call.analyzed_at && (call.result.summary || call.result.outcome) && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Results</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                {call.result.outcome && (
                  <div>
                    <Badge variant="outline">{call.result.outcome.replaceAll("_", " ")}</Badge>
                  </div>
                )}
                {call.result.summary && <p>{call.result.summary}</p>}
                {Object.keys(call.result.extracted).length > 0 && (
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 border-t pt-3">
                    {Object.entries(call.result.extracted).map(([k, v]) => (
                      <div key={k} className="contents">
                        <dt className="font-mono text-xs text-muted-foreground">{k}</dt>
                        <dd>{v === null ? "—" : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </CardContent>
            </Card>
          )}
          {LIVE.has(call.status) === false && !call.analyzed_at && (
            <p className="text-sm text-muted-foreground">Analysing the call…</p>
          )}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Details</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
                <dt className="text-muted-foreground">Agent</dt>
                <dd>
                  {call.agent_id ? (
                    <Link className="underline" href={`/orgs/${orgId}/agents/${call.agent_id}`}>
                      {call.agent_name}
                    </Link>
                  ) : (
                    "—"
                  )}
                </dd>
                {call.to_number && (
                  <>
                    <dt className="text-muted-foreground">Called</dt>
                    <dd>
                      {call.to_number} <span className="text-muted-foreground">from {call.from_number}</span>
                    </dd>
                  </>
                )}
                <dt className="text-muted-foreground">Length</dt>
                <dd>{formatDuration(call.duration_s)}</dd>
                <dt className="text-muted-foreground">End reason</dt>
                <dd>
                  {END_REASONS[call.end_reason] ?? (call.end_reason || "—")}
                  {ended?.sip_status_code && <span className="text-muted-foreground"> (SIP {ended.sip_status_code})</span>}
                </dd>
                {failure && (
                  <>
                    <dt className="text-muted-foreground">Error</dt>
                    <dd className="text-destructive">{failure}</dd>
                  </>
                )}
              </dl>
            </CardContent>
          </Card>

          {metrics && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Latency (average per reply)</CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
                  <dt className="text-muted-foreground">Reply time</dt>
                  <dd className="font-medium">{ms(metrics.avg_reply_ms)}</dd>
                  <dt className="text-muted-foreground">End of speech detected</dt>
                  <dd>{ms(metrics.avg_end_of_utterance_ms)}</dd>
                  <dt className="text-muted-foreground">LLM first token</dt>
                  <dd>{ms(metrics.avg_llm_ttft_ms)}</dd>
                  <dt className="text-muted-foreground">TTS first audio</dt>
                  <dd>{ms(metrics.avg_tts_ttfb_ms)}</dd>
                </dl>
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
